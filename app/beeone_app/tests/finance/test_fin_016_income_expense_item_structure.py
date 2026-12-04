# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
from beeone_app.tests.base import desk_names
import json
from pathlib import Path

import frappe

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.finance import enums
from beeone_app.tests.base import HiveFirmTestCase


def _options(pairs):
    return [value for value, _label in pairs]


class TestFin016IncomeExpenseItemStructure(HiveFirmTestCase):
    """Structure, permission and factory contracts for FIN-016: Income Expense Item."""

    def _json_path(self) -> Path:
        return (
            Path(__file__).resolve().parents[2]
            / "finance" / "doctype" / "income_expense_item" / "income_expense_item.json"
        )

    def _meta(self) -> dict:
        path = self._json_path()
        self.assertTrue(path.is_file(), f"Income Expense Item DocType JSON is missing: {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f.get("fieldname"): f for f in self._meta().get("fields", []) if f.get("fieldname")}

    def _select_options(self, fieldname):
        raw = self._fields()[fieldname].get("options") or ""
        return [o.strip() for o in str(raw).splitlines() if o.strip()]

    def test_doctype_is_tree(self):
        meta = self._meta()
        self.assertEqual(meta.get("name"), "Income Expense Item")
        self.assertEqual(str(meta.get("module")).strip().lower(), "finance")
        self.assertEqual(int(meta.get("is_tree") or 0), 1)
        self.assertEqual(meta.get("nsm_parent_field"), "parent_item")
        self.assertEqual(meta.get("title_field"), "title")
        self.assertFalse(any(f.get("fieldtype") == "Table" for f in meta.get("fields", [])))

    def test_fields_and_types(self):
        fields = self._fields()
        expected = {
            "code": "Data",
            "title": "Data",
            "is_group": "Check",
            "parent_item": "Link",
            "item_kind": "Select",
            "expense_class": "Select",
            "distribution_method": "Select",
            "management_account": "Link",
            "expense_element": "Data",
            "predefined_id": "Data",
            "comment": "Text",
            "deletion_mark": "Check",
        }
        for fieldname, fieldtype in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields)
                self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
        self.assertEqual(fields["parent_item"].get("options"), "Income Expense Item")
        self.assertEqual(fields["management_account"].get("options"), "Management Account")
        self.assertEqual(int(fields["expense_element"].get("length") or 0), 40)
        self.assertEqual(int(fields["predefined_id"].get("length") or 0), 40)
        self.assertEqual(int(fields["code"].get("read_only") or 0), 1)
        self.assertEqual(int(fields["code"].get("unique") or 0), 1)
        self.assertEqual(int(fields["predefined_id"].get("read_only") or 0), 1)

    def test_only_code_and_title_required_in_metadata(self):
        required = {name for name, f in self._fields().items() if int(f.get("reqd") or 0)}
        self.assertIn("title", required)
        self.assertLessEqual(required, {"code", "title"})
        for conditional in (
            "item_kind", "expense_class", "distribution_method",
            "management_account", "expense_element", "parent_item",
        ):
            with self.subTest(fieldname=conditional):
                self.assertNotIn(conditional, required)

    def test_select_options_from_enums(self):
        self.assertEqual(self._select_options("item_kind"), _options(enums.ITEM_KIND))
        self.assertEqual(self._select_options("expense_class"), _options(enums.EXPENSE_CLASS))
        self.assertEqual(
            self._select_options("distribution_method"), _options(enums.DISTRIBUTION_METHOD)
        )

    def test_code_title_lengths(self):
        fields = self._fields()
        self.assertEqual(fields["code"].get("fieldtype"), "Data")
        self.assertEqual(int(fields["code"].get("length") or 0), 9)
        self.assertEqual(fields["title"].get("fieldtype"), "Data")
        self.assertEqual(int(fields["title"].get("length") or 0), 100)
        self.assertTrue(fields["title"].get("reqd"))

    def test_base_class(self):
        module = importlib.import_module(
            "beeone_app.finance.doctype.income_expense_item.income_expense_item"
        )
        self.assertTrue(issubclass(module.IncomeExpenseItem, HiveFirmCatalog))

    def test_factory_creates_expense_item(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        item = make_income_expense_item()
        self.assertEqual(item.item_kind, "expense")
        self.assertEqual(item.expense_class, "direct")
        self.assertEqual(item.expense_element, "Інші операційні витрати")
        self.assertEqual(
            frappe.db.get_value("Management Account", item.management_account, "code"), "70"
        )
        other = make_income_expense_item()
        self.assertNotEqual(item.title, other.title)

    def test_accountant_full_rights(self):
        with self.as_user(["Бухгалтер-обліковець"]):
            from beeone_app.tests.factories.finance import make_income_expense_item

            item = make_income_expense_item()
            item.comment = "updated"
            item.save()
            self.assertEqual(frappe.db.get_value("Income Expense Item", item.name, "comment"), "updated")
            self.assertTrue(frappe.has_permission("Income Expense Item", "create"))
            self.assertTrue(frappe.has_permission("Income Expense Item", "write"))

    def test_manager_full_rights(self):
        with self.as_user(["Керівник"]):
            self.assertTrue(frappe.has_permission("Income Expense Item", "create"))
            self.assertTrue(frappe.has_permission("Income Expense Item", "write"))

    def test_purchaser_read_only(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        item = make_income_expense_item()
        with self.as_user(["Закупівельник"]):
            self.assertTrue(frappe.has_permission("Income Expense Item", "read", doc=item.name))
            self.assertFalse(frappe.has_permission("Income Expense Item", "write"))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": "Income Expense Item",
                    "title": "Purchaser denied item",
                    "item_kind": "expense",
                }).insert()

    def test_sales_manager_read_only(self):
        from beeone_app.tests.factories.finance import make_income_expense_item

        item = make_income_expense_item()
        with self.as_user(["Менеджер з продажу"]):
            self.assertTrue(frappe.has_permission("Income Expense Item", "read", doc=item.name))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({
                    "doctype": "Income Expense Item",
                    "title": "Sales denied item",
                    "item_kind": "expense",
                }).insert()

    def test_desk_entry(self):
        from beeone_app.finance.platform import DESK

        self.assertIn("Income Expense Item", desk_names(DESK["finance"]))
        self.assertIn("Business Line", desk_names(DESK["finance"]))
        self.assertIn("Management Account", desk_names(DESK["finance"]))

    def test_search_fields(self):
        raw = self._meta().get("search_fields") or ""
        self.assertEqual([s.strip() for s in raw.split(",") if s.strip()], ["title", "code"])

    def test_form_script_groups(self):
        js = self._json_path().with_suffix(".js")
        self.assertTrue(js.is_file(), f"Form script is missing: {js}")
        text = js.read_text(encoding="utf-8")
        for label in ("Основне", "Розподіл", "Рахунок"):
            with self.subTest(label=label):
                self.assertIn(label, text)
