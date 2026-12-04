# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Responsible Person"
READ_ROLES = ["Комірник", "Касир", "Менеджер з продажу", "Закупівельник", "Бухгалтер-обліковець", "Керівник", "Адміністратор"]
WRITE_ROLES = ["Бухгалтер-обліковець", "Керівник", "Адміністратор"]
NO_WRITE_ROLES = ["Комірник", "Касир"]
KINDS = ["head", "chief_accountant", "cashier", "storekeeper", "vat_authorized"]
DENIED = (frappe.PermissionError, PermissionError)


class TestKom014ResponsiblePerson(HiveFirmTestCase):
    """Structure, permission, desk and factory contracts for KOM-014 per docs/компанія/відповідальні-особи.md."""

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "company" / "doctype" / "responsible_person" / "responsible_person.json"
        self.assertTrue(path.is_file(), f"DocType JSON is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _factory(self, name):
        module = importlib.import_module("beeone_app.tests.factories.company")
        fn = getattr(module, name, None)
        self.assertIsNotNone(fn, f"Factory helper {name} is missing")
        return fn

    def _make(self, **values):
        return self._factory("make_responsible_person")(**values)

    def _installed(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Responsible Person is not installed")

    def _raw_values(self, **overrides):
        self._installed()
        values = {
            "doctype": DOCTYPE,
            "organization": self._factory("make_organization")().name,
            "responsible_kind": "head",
            "valid_from": "2026-01-01",
            "person_name": "Петренко Петро Петрович",
            "position_name": "Керівник",
        }
        values.update(overrides)
        return values

    # ------------------------------------------------------------------ structure

    def test_doctype_fields(self):
        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        fields = self._fields()
        expected = {
            "code": ("Data", 9),
            "organization": ("Link", None),
            "responsible_kind": ("Select", None),
            "valid_from": ("Date", None),
            "employee": ("Link", None),
            "person_name": ("Data", 150),
            "position_name": ("Data", 100),
            "title": ("Data", 200),
            "comment": ("Text", None),
            "deletion_mark": ("Check", None),
        }
        for fieldname, (fieldtype, length) in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
                if length is not None:
                    self.assertEqual(int(fields[fieldname].get("length") or 0), length)
        for name in ("organization", "responsible_kind", "valid_from", "person_name", "position_name"):
            with self.subTest(required=name):
                self.assertTrue(bool(fields[name].get("reqd")))
        for name in ("employee", "comment", "deletion_mark"):
            with self.subTest(optional=name):
                self.assertFalse(bool(fields[name].get("reqd")))
        for name in ("code", "title"):
            with self.subTest(read_only=name):
                self.assertTrue(bool(fields[name].get("read_only")))

    def test_responsible_kind_options(self):
        from beeone_app.company import enums

        options = self._fields()["responsible_kind"].get("options")
        self.assertEqual(options, enums.options("responsible_kind"))
        self.assertEqual([o for o in options.split("\n") if o], KINDS)

    def test_links(self):
        fields = self._fields()
        self.assertEqual(fields["organization"].get("options"), "Organization")
        self.assertEqual(fields["employee"].get("options"), "Employee")

    def test_class_is_catalog(self):
        data = self._doctype_json()
        self.assertEqual(data.get("title_field"), "title")
        search = [s.strip() for s in (data.get("search_fields") or "").split(",") if s.strip()]
        self.assertEqual(search, ["person_name", "responsible_kind"])
        self.assertFalse(data.get("is_tree"))
        self.assertIn("deletion_mark", self._fields())
        mod = importlib.import_module("beeone_app.company.doctype.responsible_person.responsible_person")
        from beeone_app.core.catalog import HiveFirmCatalog

        cls = getattr(mod, "ResponsiblePerson", None)
        self.assertIsNotNone(cls, "Class ResponsiblePerson is missing")
        self.assertTrue(issubclass(cls, HiveFirmCatalog))

    def test_no_hierarchy_no_child_tables_no_owner(self):
        data = self._doctype_json()
        fields = self._fields()
        for name in ("is_group", "parent_responsible_person", "owner_type", "owner_doctype", "owner"):
            self.assertNotIn(name, fields)
        tables = [f for f in data["fields"] if f.get("fieldtype") in ("Table", "Table MultiSelect")]
        self.assertEqual(tables, [])

    def test_code_autonumber(self):
        """Code is a 9-digit string; name == code."""
        self._installed()
        frappe.db.delete(DOCTYPE)
        first = self._make()
        second = self._make()
        self.assertEqual(first.code, "000000001")
        self.assertEqual(first.name, first.code)
        self.assertEqual(second.code, "000000002")

    def test_copy_clears_code_and_mark(self):
        fields = self._fields()
        for name in ("code", "deletion_mark"):
            self.assertTrue(bool(fields[name].get("no_copy")), f"{name} must be no_copy")
        for name in ("organization", "responsible_kind", "employee", "person_name", "position_name"):
            self.assertFalse(bool(fields[name].get("no_copy")), f"{name} must be copied")

    # ------------------------------------------------------------------ permissions

    def test_permissions_read_all(self):
        self._installed()
        doc = self._make()
        for role in READ_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                frappe.get_doc(DOCTYPE, doc.name).check_permission("read")
                self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name"), [doc.name])

    def test_permissions_write_roles(self):
        for role in WRITE_ROLES:
            # a record of the current period: past periods are changed only by Адміністратор and Керівник
            values = self._raw_values(valid_from=frappe.utils.nowdate())
            with self.subTest(role=role), self.as_user([role]):
                doc = frappe.get_doc(values).insert()
                self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
                doc.comment = "змінено " + role
                doc.save()
                self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "comment"), "змінено " + role)

    def test_past_period_changed_only_by_admin_and_head(self):
        """docs/компанія/відповідальні-особи.md, Права: записи минулих періодів змінюють лише «Адміністратор» і «Керівник»."""
        past = self._make()
        with self.as_user(["Бухгалтер-обліковець"]):
            doc = frappe.get_doc(DOCTYPE, past.name)
            doc.comment = "змінено"
            with self.assertRaisesRegex(frappe.PermissionError, "минулих періодів"):
                doc.save()
            with self.assertRaises(frappe.PermissionError):
                frappe.delete_doc(DOCTYPE, past.name)
        self.assertTrue(frappe.db.exists(DOCTYPE, past.name))
        for role in ("Керівник", "Адміністратор"):
            with self.subTest(role=role), self.as_user([role]):
                doc = frappe.get_doc(DOCTYPE, past.name)
                doc.comment = "змінено " + role
                doc.save()
            self.assertEqual(frappe.db.get_value(DOCTYPE, past.name, "comment"), "змінено " + role)

    def test_permissions_denied_roles(self):
        values = self._raw_values()
        existing = self._make()
        for role in NO_WRITE_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
                with self.assertRaises(DENIED):
                    frappe.get_doc(values).insert()
                doc = frappe.get_doc(DOCTYPE, existing.name)
                doc.comment = "змінено " + role
                with self.assertRaises(DENIED):
                    doc.save()
                with self.assertRaises(DENIED):
                    frappe.delete_doc(DOCTYPE, existing.name)
        self.assertFalse(frappe.db.get_value(DOCTYPE, existing.name, "comment"))
        self.assertTrue(frappe.db.exists(DOCTYPE, existing.name))

    def test_permissions_delete_roles(self):
        self._installed()
        for role in WRITE_ROLES:
            doc = self._make(valid_from=frappe.utils.nowdate())
            with self.subTest(role=role), self.as_user([role]):
                frappe.delete_doc(DOCTYPE, doc.name)
            self.assertFalse(frappe.db.exists(DOCTYPE, doc.name))

    # ------------------------------------------------------------------ platform

    def test_desk_entry(self):
        from beeone_app.company.platform import CHANGE_LOG, DESK

        def name(item):
            return item.get("doctype") if isinstance(item, dict) else item

        self.assertIn(DOCTYPE, [name(i) for i in DESK["company"]])
        self.assertNotIn(DOCTYPE, CHANGE_LOG)
        for existing in ("Additional Attribute Kind", "Numbering Setting", "User Default"):
            self.assertIn(existing, [name(i) for i in DESK["company"]])

        from beeone_app.core.desk import get_desk_sections

        with self.as_user(["Адміністратор"]):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        self.assertIn(DOCTYPE, [i.get("doctype") for i in items])

    # ------------------------------------------------------------------ factory

    def test_factory(self):
        self._installed()
        doc = self._make()
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertTrue(frappe.db.exists("Organization", doc.organization))
        self.assertEqual(doc.responsible_kind, "head")
        self.assertEqual(str(doc.valid_from), "2026-01-01")
        self.assertEqual(doc.person_name, "Іваненко Іван Іванович")
        self.assertEqual(doc.position_name, "Керівник")
        second = self._make()
        self.assertNotEqual(second.organization, doc.organization)
        custom = self._make(responsible_kind="cashier", position_name="Касир")
        self.assertEqual(custom.responsible_kind, "cashier")

    def test_factory_requires_create_permission(self):
        self._installed()
        make = self._factory("make_responsible_person")
        with self.as_user(["Комірник"]):
            with self.assertRaises(DENIED):
                make()

    # ------------------------------------------------------------------ translations

    def test_uk_labels(self):
        import csv

        path = self._app_root() / "company" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            mapping = {r[0]: r[1] for r in csv.reader(stream) if len(r) >= 2}
        self.assertTrue(mapping.get(DOCTYPE), "No uk translation for the DocType name")
        for fieldname, field in self._fields().items():
            label = field.get("label")
            if label and field.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break"):
                with self.subTest(label_of=fieldname):
                    self.assertTrue(mapping.get(label), f"No uk translation for label '{label}'")
