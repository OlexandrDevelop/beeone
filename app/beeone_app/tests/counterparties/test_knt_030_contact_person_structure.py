# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.counterparties import enums
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make

DOCTYPE = "Contact Person"


def make_contact_person(*args, **kwargs):
    try:
        from beeone_app.tests.factories.counterparties import (
            make_contact_person as factory,
        )
    except (ImportError, AttributeError):
        raise AssertionError("Factory make_contact_person is not implemented") from None
    return factory(*args, **kwargs)


class TestKnt030ContactPersonStructure(HiveFirmTestCase):
    """Contract tests for the Contact Person catalog (KNT-030)."""

    def _load_doctype(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "counterparties" / "doctype" / "contact_person" / "contact_person.json"
        )
        if not path.is_file():
            self.fail(f"Contact Person DocType JSON is missing: {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self):
        meta = self._load_doctype()
        return meta, {f.get("fieldname"): f for f in meta.get("fields", [])}

    def _permissions(self, role):
        return [p for p in self._load_doctype().get("permissions", []) if p.get("role") == role]

    def _values(self, **overrides):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Contact Person is missing")
        values = {
            "doctype": DOCTYPE,
            "contact_name": f"Іваненко Іван {frappe.generate_hash(length=6)}",
            "counterparty": make("Counterparty").name,
        }
        values.update(overrides)
        return values

    # ---- structure -------------------------------------------------------

    def test_doctype_fields(self):
        meta, fields = self._fields()
        self.assertEqual(meta.get("name"), DOCTYPE)
        self.assertEqual(meta.get("module"), "Counterparties")
        expected = {
            "contact_name": "Data",
            "counterparty": "Link",
            "position": "Data",
            "contact_role": "Select",
            "birth_date": "Date",
            "is_main": "Check",
            "main_phone": "Data",
            "main_email": "Data",
            "comment": "Text",
            "deletion_mark": "Check",
        }
        for name, fieldtype in expected.items():
            self.assertIn(name, fields, name)
            self.assertEqual(fields[name].get("fieldtype"), fieldtype, name)
        self.assertEqual(int(fields["contact_name"].get("length") or 0), 150)
        self.assertEqual(int(fields["position"].get("length") or 0), 100)
        self.assertEqual(int(fields["main_phone"].get("length") or 0), 100)
        self.assertEqual(int(fields["main_email"].get("length") or 0), 100)
        self.assertEqual(fields["counterparty"].get("options"), "Counterparty")
        self.assertFalse(any(f.get("fieldtype") in ("Table", "Table MultiSelect")
                             for f in fields.values()))

    def test_base_class_title_and_search(self):
        meta, fields = self._fields()
        module = importlib.import_module(
            "beeone_app.counterparties.doctype.contact_person.contact_person"
        )
        self.assertTrue(issubclass(module.ContactPerson, HiveFirmCatalog))
        self.assertEqual(meta.get("title_field"), "contact_name")
        search = [s.strip() for s in (meta.get("search_fields") or "").split(",")]
        for name in ("contact_name", "position", "main_phone", "main_email"):
            self.assertIn(name, search)
        self.assertFalse(meta.get("is_tree"))
        self.assertNotIn("is_group", fields)
        self.assertNotIn("code", fields)

    def test_owner_hierarchy_field(self):
        self._load_doctype()
        rows = frappe.get_all(
            "Catalog",
            filters={"catalog_doctype": DOCTYPE},
            fields=["has_groups", "has_owner_hierarchy", "owner_hierarchy_field"],
        )
        self.assertEqual(len(rows), 1, "Catalog record for Contact Person is missing")
        self.assertTrue(rows[0].has_owner_hierarchy)
        self.assertEqual(rows[0].owner_hierarchy_field, "counterparty")
        self.assertFalse(rows[0].has_groups)

    def test_computed_fields_read_only(self):
        _, fields = self._fields()
        for name in ("main_phone", "main_email"):
            self.assertTrue(fields[name].get("read_only"), name)
        for name in ("contact_name", "position", "comment", "is_main"):
            self.assertFalse(fields[name].get("read_only"), name)

    def test_role_options(self):
        _, fields = self._fields()
        options = [o for o in (fields["contact_role"].get("options") or "").split("\n") if o]
        self.assertEqual(len(options), 6)
        self.assertEqual(set(options), set(enums.ids("contact_role")))
        self.assertFalse(fields["contact_role"].get("reqd"))

    def test_required(self):
        _, fields = self._fields()
        self.assertTrue(fields["contact_name"].get("reqd"))
        self.assertTrue(fields["counterparty"].get("reqd"))
        for name in ("position", "contact_role", "birth_date", "comment"):
            self.assertFalse(fields[name].get("reqd"), name)

    def test_permissions_matrix(self):
        def flags(role):
            rows = [p for p in self._permissions(role) if not int(p.get("permlevel") or 0)]
            return {k: any(p.get(k) for p in rows) for k in ("read", "create", "write", "delete")}

        for role in ("Менеджер з продажу", "Закупівельник"):
            got = flags(role)
            self.assertTrue(got["read"] and got["create"] and got["write"], role)
            self.assertFalse(got["delete"], role)
        got = flags("Комірник")
        self.assertTrue(got["read"])
        self.assertFalse(got["create"] or got["write"] or got["delete"])
        for role in ("Керівник", "Адміністратор"):
            got = flags(role)
            self.assertTrue(all(got.values()), role)
        for role in ("Касир", "Технолог"):
            self.assertFalse(self._permissions(role), role)

    def test_deletion_mark_permlevel(self):
        _, fields = self._fields()
        self.assertEqual(int(fields["deletion_mark"].get("permlevel") or 0), 1)
        for role in ("Керівник", "Адміністратор"):
            self.assertTrue(any(
                int(p.get("permlevel") or 0) == 1 and p.get("write")
                for p in self._permissions(role)), role)
        for role in ("Менеджер з продажу", "Закупівельник"):
            self.assertFalse(any(
                int(p.get("permlevel") or 0) == 1 and p.get("write")
                for p in self._permissions(role)), role)

    # ---- behaviour -------------------------------------------------------

    def test_manager_can_create_not_mark(self):
        values = self._values()
        with self.as_user(["Менеджер з продажу"]):
            doc = frappe.get_doc(values).insert()
            self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=doc))
            doc.deletion_mark = 1
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                doc.save()

    def test_buyer_can_create(self):
        values = self._values()
        with self.as_user(["Закупівельник"]):
            doc = frappe.get_doc(values).insert()
            self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

    def test_head_can_mark(self):
        person = make_contact_person()
        with self.as_user(["Керівник"]):
            doc = frappe.get_doc(DOCTYPE, person.name)
            doc.deletion_mark = 1
            doc.save()
            self.assertEqual(int(frappe.db.get_value(DOCTYPE, person.name, "deletion_mark")), 1)

    def test_storekeeper_read_only(self):
        person = make_contact_person()
        values = self._values()
        with self.as_user(["Комірник"]):
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=person))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc(values).insert()

    def test_cashier_no_access(self):
        person = make_contact_person()
        with self.as_user(["Касир"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=person))

    def test_factory(self):
        person = make_contact_person()
        self.assertTrue(frappe.db.exists(DOCTYPE, person.name))
        self.assertTrue(person.counterparty)
        self.assertTrue(frappe.db.exists("Counterparty", person.counterparty))
        self.assertTrue(person.contact_name)
        other = make_contact_person()
        self.assertNotEqual(person.contact_name, other.contact_name)

    def test_factory_overrides_owner_and_values(self):
        owner = make("Counterparty")
        person = make_contact_person(counterparty=owner.name, contact_name="Петренко Петро")
        self.assertEqual(person.counterparty, owner.name)
        self.assertEqual(person.contact_name, "Петренко Петро")

    def test_desk(self):
        platform = importlib.import_module("beeone_app.counterparties.platform")
        for section in ("sales", "purchases", "crm"):
            self.assertIn(DOCTYPE, desk_names(platform.DESK[section]), section)
        self.assertIn("Counterparty Access Group", desk_names(platform.DESK["sales"]))
