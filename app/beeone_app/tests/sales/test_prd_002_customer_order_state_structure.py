# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe

from beeone_app.core.catalog import BeeOneCatalog
from beeone_app.tests.base import BeeOneTestCase


def make_customer_order_state(**values):
    try:
        from beeone_app.tests.factories.sales import make_customer_order_state as factory
    except (ImportError, AttributeError) as exc:
        raise AssertionError("Factory make_customer_order_state is missing") from exc
    return factory(**values)


class TestPrd002CustomerOrderStateStructure(BeeOneTestCase):
    """Structure contract for the Customer Order State catalog (PRD-002)."""

    def _doctype_json(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "sales" / "doctype" / "customer_order_state"
            / "customer_order_state.json"
        )
        self.assertTrue(path.is_file(), f"Customer Order State DocType JSON is missing: {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self, meta):
        return {field.get("fieldname"): field for field in meta.get("fields", [])}

    def test_doctype_exists_and_catalog_base(self):
        meta = self._doctype_json()
        self.assertEqual(meta.get("name"), "Customer Order State")
        self.assertEqual(meta.get("module"), "Sales")
        self.assertEqual(meta.get("title_field"), "title")
        self.assertEqual(meta.get("search_fields"), "title")
        self.assertFalse(meta.get("is_tree"))

        controller = importlib.import_module(
            "beeone_app.sales.doctype.customer_order_state.customer_order_state"
        )
        self.assertTrue(issubclass(controller.CustomerOrderState, BeeOneCatalog))

    def test_fields_types_and_required(self):
        fields = self._fields(self._doctype_json())
        expected = {
            "code": ("Data", 9),
            "title": ("Data", 60),
            "color": ("Data", 7),
            "sort_order": ("Int", None),
        }
        for name, (fieldtype, length) in expected.items():
            with self.subTest(field=name):
                self.assertIn(name, fields)
                self.assertEqual(fields[name].get("fieldtype"), fieldtype)
                if length is not None:
                    self.assertEqual(int(fields[name].get("length") or 0), length)
        for name in ("code", "title", "state_group"):
            with self.subTest(required=name):
                self.assertTrue(fields[name].get("reqd"), f"{name} must be required")
        self.assertTrue(fields["code"].get("read_only"))
        self.assertTrue(fields["code"].get("unique"))

    def test_state_group_options(self):
        fields = self._fields(self._doctype_json())
        options = [value.strip() for value in (fields["state_group"].get("options") or "").splitlines() if value.strip()]
        self.assertEqual(options, ["open", "in_progress", "completed", "canceled"])
        self.assertEqual(fields["state_group"].get("default"), "open")

    def test_no_child_tables_no_hierarchy(self):
        meta = self._doctype_json()
        self.assertFalse(any(field.get("fieldtype") == "Table" for field in meta.get("fields", [])))
        self.assertFalse(meta.get("is_tree"))
        self.assertNotIn("is_group", self._fields(meta))
        self.assertNotIn("parent_customer_order_state", self._fields(meta))
        self.assertNotIn("owner", self._fields(meta))

    def test_has_deletion_mark_and_predefined_id(self):
        fields = self._fields(self._doctype_json())
        self.assertEqual(fields["deletion_mark"].get("fieldtype"), "Check")
        self.assertEqual(fields["predefined_id"].get("fieldtype"), "Data")
        self.assertTrue(fields["predefined_id"].get("read_only"))

    def test_roles_permissions(self):
        permissions = {item.get("role"): item for item in self._doctype_json().get("permissions", [])}
        readers = ("Менеджер з продажу", "Комірник", "Бухгалтер", "Керівник", "Адміністратор")
        for role in readers:
            with self.subTest(role=role):
                self.assertIn(role, permissions)
                self.assertTrue(permissions[role].get("read"))

        manager = permissions["Менеджер з продажу"]
        for permission in ("create", "write", "delete", "submit", "cancel", "amend"):
            self.assertFalse(manager.get(permission), f"Sales manager must not have {permission}")

        for role in ("Керівник", "Адміністратор"):
            with self.subTest(role=role):
                self.assertTrue(permissions[role].get("create"))
                self.assertTrue(permissions[role].get("write"))
        self.assertTrue(permissions["Адміністратор"].get("delete"))
        self.assertFalse(permissions["Керівник"].get("delete"))

    def test_deletion_mark_field_permlevel(self):
        fields = self._fields(self._doctype_json())
        self.assertEqual(int(fields["deletion_mark"].get("permlevel") or 0), 1)
        doc = make_customer_order_state()
        with self.as_user(["Керівник"]):
            doc.deletion_mark = 1
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                doc.save()

    def test_no_desk_entry(self):
        # T-2778: the states of the order are not shown to the users
        platform = importlib.import_module("beeone_app.sales.platform")
        self.assertNotIn("Customer Order State", desk_names(platform.DESK["sales"]))

    def test_factory_creates_record(self):
        state = make_customer_order_state()
        self.assertTrue(state.name)
        self.assertEqual(state.state_group, "open")
        self.assertTrue(frappe.db.exists("Customer Order State", state.name))

