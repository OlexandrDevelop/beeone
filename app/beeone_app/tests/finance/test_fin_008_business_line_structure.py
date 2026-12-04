# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.tests.base import HiveFirmTestCase


class TestFin008BusinessLineStructure(HiveFirmTestCase):
    """Contract tests for the FIN-008 Business Line catalog."""

    def _load_doctype(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "finance" / "doctype" / "business_line" / "business_line.json"
        )
        self.assertTrue(path.is_file(), f"Business Line DocType JSON is missing: {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def test_doctype_exists_with_fields(self):
        meta = self._load_doctype()
        self.assertEqual(meta.get("name"), "Business Line")
        self.assertEqual(meta.get("module"), "Finance")
        fields = {field.get("fieldname"): field for field in meta.get("fields", [])}
        expected_types = {
            "code": "Data",
            "title": "Data",
            "is_overhead": "Check",
            "predefined_id": "Data",
            "comment": "Text",
            "deletion_mark": "Check",
        }
        for fieldname, fieldtype in expected_types.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
        self.assertFalse(meta.get("is_tree"))
        self.assertFalse(any(field.get("fieldtype") == "Table" for field in fields.values()))
        self.assertEqual(meta.get("title_field"), "title")
        self.assertEqual(meta.get("autoname"), "NL-.#####")

    def test_title_required_and_unique_index(self):
        meta = self._load_doctype()
        fields = {field.get("fieldname"): field for field in meta.get("fields", [])}
        self.assertTrue(fields["title"].get("reqd"))
        self.assertEqual(int(fields["title"].get("unique") or 0), 1)
        with self.assertRaises(Exception):
            frappe.get_doc({"doctype": "Business Line"}).insert()

    def test_code_length_9(self):
        fields = {field.get("fieldname"): field for field in self._load_doctype()["fields"]}
        self.assertEqual(fields["code"].get("fieldtype"), "Data")
        self.assertEqual(int(fields["code"].get("length") or 0), 9)

    def test_is_overhead_default_zero(self):
        doc = frappe.new_doc("Business Line")
        self.assertEqual(int(doc.is_overhead or 0), 0)

    def test_base_class(self):
        module = importlib.import_module(
            "beeone_app.finance.doctype.business_line.business_line"
        )
        self.assertTrue(issubclass(module.BusinessLine, HiveFirmCatalog))

    def test_accountant_full_rights(self):
        with self.as_user(["Бухгалтер-обліковець"]):
            doc = frappe.get_doc({
                "doctype": "Business Line",
                "title": "Accountant line",
            }).insert()
            doc.title = "Updated accountant line"
            doc.save()
            self.assertEqual(doc.title, "Updated accountant line")

    def test_sales_manager_read_only(self):
        with self.as_user(["Менеджер з продажу"]):
            self.assertTrue(frappe.has_permission("Business Line", "read"))
            with self.assertRaises((frappe.PermissionError, PermissionError)):
                frappe.get_doc({
                    "doctype": "Business Line",
                    "title": "Sales manager forbidden line",
                }).insert()

    def test_factory_make_business_line(self):
        factory = getattr(
            importlib.import_module("beeone_app.tests.factories.finance"),
            "make_business_line",
        )
        first = factory()
        second = factory()
        self.assertTrue(first.name)
        self.assertTrue(second.name)
        self.assertNotEqual(first.title, second.title)
        self.assertTrue(frappe.db.exists("Business Line", first.name))

    def test_desk_entry(self):
        platform = importlib.import_module("beeone_app.finance.platform")
        self.assertIn("Business Line", desk_names(platform.DESK["finance"]))

    def test_search_fields(self):
        fields = [
            field.strip()
            for field in (self._load_doctype().get("search_fields") or "").split(",")
            if field.strip()
        ]
        self.assertIn("title", fields)
        self.assertIn("code", fields)
