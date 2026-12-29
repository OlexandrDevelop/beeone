# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe

from beeone_app.core.catalog import BeeOneCatalog
from beeone_app.tests.base import BeeOneTestCase

PERM_ERRORS = (frappe.PermissionError, PermissionError)


def _factory(name):
    try:
        module = importlib.import_module("beeone_app.tests.factories.counterparties")
        return getattr(module, name)
    except (ImportError, AttributeError) as exc:
        raise NotImplementedError(f"Factory {name} is not implemented") from exc


def make_counterparty(**values):
    return _factory("make_counterparty")(**values)


def make_counterparty_group(**values):
    return _factory("make_counterparty_group")(**values)


class TestKnt006CounterpartyStructure(BeeOneTestCase):
    """Contract tests for the Counterparty catalog (KNT-006)."""

    def _load_doctype(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "counterparties" / "doctype" / "counterparty" / "counterparty.json"
        )
        if not path.is_file():
            self.fail(f"Counterparty DocType JSON is missing: {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self):
        return {f.get("fieldname"): f for f in self._load_doctype().get("fields", [])}

    def test_doctype_fields(self):
        meta = self._load_doctype()
        self.assertEqual(meta.get("name"), "Counterparty")
        self.assertEqual(meta.get("module"), "Counterparties")
        fields = self._fields()
        expected = {
            "code": ("Data", 11),
            "counterparty_name": ("Data", 100),
            "is_group": ("Check", None),
            "parent_counterparty": ("Link", None),
            "full_name": ("Data", 250),
            "counterparty_kind": ("Select", None),
            "edrpou": ("Data", 10),
            "itn": ("Data", 12),
            "is_customer": ("Check", None),
            "is_supplier": ("Check", None),
            "is_other_party": ("Check", None),
            "is_consignor": ("Check", None),
            "is_commission_agent": ("Check", None),
            "branch_code": ("Data", 4),
            "access_group": ("Link", None),
            "comment": ("Text", None),
            "deletion_mark": ("Check", None),
            "main_phone": ("Data", 100),
            "main_email": ("Data", 100),
            "legal_address": ("Data", 500),
        }
        for fieldname, (fieldtype, length) in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
                if length:
                    self.assertEqual(int(fields[fieldname].get("length") or 0), length)
        self.assertTrue(fields["counterparty_name"].get("reqd"))
        self.assertEqual(fields["parent_counterparty"].get("options"), "Counterparty")
        self.assertEqual(fields["access_group"].get("options"), "Counterparty Access Group")
        self.assertTrue(int(fields["code"].get("unique") or 0))

    def test_base_class_and_hierarchy(self):
        module = importlib.import_module(
            "beeone_app.counterparties.doctype.counterparty.counterparty"
        )
        self.assertTrue(issubclass(module.Counterparty, BeeOneCatalog))
        meta = self._load_doctype()
        fields = self._fields()
        self.assertIn("is_group", fields)
        self.assertIn("parent_counterparty", fields)
        self.assertTrue(meta.get("has_groups") or meta.get("is_tree"))
        # «Контактні особи» and «Банківські рахунки» are views of their catalogs (counterparties/card_rows.py)
        tables = {n: f.get("options") for n, f in fields.items() if f.get("fieldtype") == "Table"}
        self.assertEqual(tables, {"contact_rows": "Counterparty Contact Row", "account_rows": "Counterparty Account Row"})
        self.assertTrue(all(fields[n].get("is_virtual") for n in tables))
        self.assertNotIn("owner_field", meta)

    def test_kind_options(self):
        options = (self._fields()["counterparty_kind"].get("options") or "").split("\n")
        options = {o.strip() for o in options if o.strip()}
        for value in ("legal_entity", "sole_proprietor", "individual"):
            with self.subTest(value=value):
                self.assertIn(value, options)

    def test_computed_fields_read_only(self):
        fields = self._fields()
        for fieldname in ("main_phone", "main_email", "legal_address", "code"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(int(fields[fieldname].get("read_only") or 0))

    def test_title_field(self):
        self.assertEqual(self._load_doctype().get("title_field"), "counterparty_name")

    def test_search_fields(self):
        names = [
            s.strip()
            for s in (self._load_doctype().get("search_fields") or "").split(",")
            if s.strip()
        ]
        for fieldname in ("counterparty_name", "full_name", "code", "edrpou", "itn",
                          "main_phone", "main_email"):
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, names)

    def test_indexes_and_permlevel(self):
        fields = self._fields()
        for fieldname in ("edrpou", "itn", "counterparty_name", "parent_counterparty",
                          "access_group"):
            with self.subTest(fieldname=fieldname):
                self.assertTrue(
                    int(fields[fieldname].get("search_index") or 0)
                    or int(fields[fieldname].get("unique") or 0)
                )
        self.assertEqual(int(fields["deletion_mark"].get("permlevel") or 0), 1)

    def test_factory_element_and_group(self):
        element = make_counterparty()
        self.assertEqual(int(element.is_group or 0), 0)
        self.assertEqual(int(element.is_customer or 0), 1)
        self.assertEqual(element.counterparty_kind, "legal_entity")
        self.assertTrue(element.code)
        self.assertEqual(element.name, element.code)
        other = make_counterparty()
        self.assertNotEqual(element.counterparty_name, other.counterparty_name)
        group = make_counterparty_group()
        self.assertEqual(int(group.is_group), 1)
        child = make_counterparty(parent_counterparty=group.name)
        self.assertEqual(child.parent_counterparty, group.name)
        self.assertTrue(frappe.db.exists("Counterparty", child.name))

    def test_manager_can_create_not_mark(self):
        doc = make_counterparty()
        with self.as_user(["Менеджер з продажу"]):
            self.assertTrue(frappe.has_permission("Counterparty", "read"))
            self.assertTrue(frappe.has_permission("Counterparty", "create"))
            created = frappe.get_doc({
                "doctype": "Counterparty",
                "counterparty_name": "Створений менеджером",
                "counterparty_kind": "legal_entity",
                "is_customer": 1,
            }).insert()
            self.assertTrue(frappe.db.exists("Counterparty", created.name))
            self.assertFalse(frappe.has_permission("Counterparty", "delete"))
            target = frappe.get_doc("Counterparty", doc.name)
            target.deletion_mark = 1
            with self.assertRaises(PERM_ERRORS):
                target.save()
        self.assertEqual(int(frappe.db.get_value("Counterparty", doc.name, "deletion_mark")), 0)

    def test_purchaser_can_create(self):
        with self.as_user(["Закупівельник"]):
            created = frappe.get_doc({
                "doctype": "Counterparty",
                "counterparty_name": "Створений закупівельником",
                "counterparty_kind": "legal_entity",
                "is_supplier": 1,
            }).insert()
            created.full_name = "Повна назва"
            created.save()
            self.assertEqual(created.full_name, "Повна назва")

    def test_head_can_mark(self):
        doc = make_counterparty()
        with self.as_user(["Керівник"]):
            target = frappe.get_doc("Counterparty", doc.name)
            target.deletion_mark = 1
            target.save()
        self.assertEqual(int(frappe.db.get_value("Counterparty", doc.name, "deletion_mark")), 1)

    def test_storekeeper_read_only(self):
        doc = make_counterparty()
        with self.as_user(["Комірник"]):
            self.assertTrue(frappe.has_permission("Counterparty", "read"))
            self.assertTrue(frappe.get_doc("Counterparty", doc.name))
            with self.assertRaises(PERM_ERRORS):
                frappe.get_doc({
                    "doctype": "Counterparty",
                    "counterparty_name": "Заборонено комірнику",
                    "counterparty_kind": "legal_entity",
                    "is_supplier": 1,
                }).insert()

    def test_unrelated_role_no_access(self):
        doc = make_counterparty()
        with self.as_user(["Касир"]):
            self.assertFalse(frappe.has_permission("Counterparty", "read"))
            with self.assertRaises(PERM_ERRORS):
                frappe.get_doc("Counterparty", doc.name).check_permission("read")

    def test_desk_and_change_log(self):
        platform = importlib.import_module("beeone_app.counterparties.platform")
        for section in ("sales", "purchases", "crm"):
            with self.subTest(section=section):
                self.assertIn("Counterparty", desk_names(platform.DESK[section]))
        self.assertIn("Counterparty Access Group", desk_names(platform.DESK["sales"]))
        self.assertIn("Counterparty", platform.CHANGE_LOG)

    def test_translations(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "counterparties" / "translations" / "uk.csv"
        )
        content = path.read_text(encoding="utf-8")
        for source in ("Counterparty", "Parent Counterparty"):
            with self.subTest(source=source):
                self.assertTrue(
                    any(line.split(",")[0].strip('"') == source for line in content.splitlines()),
                    f"{source} has no uk translation",
                )
