# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
import json
from pathlib import Path
import sys
import unittest

_repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))

import frappe
from frappe.tests import IntegrationTestCase


class TestBuh002LedgerAccountStructure(IntegrationTestCase):
    def _json(self, *parts):
        path = Path(__file__).resolve().parents[2] / "ledger" / "doctype" / Path(*parts)
        self.assertTrue(path.is_file(), f"Required DocType definition is missing: {path}")
        return json.loads(path.read_text(encoding="utf-8"))

    def _assert_account_doctype_available(self):
        self.assertTrue(
            (Path(__file__).resolve().parents[2] / "ledger" / "doctype" / "ledger_account" / "ledger_account.json").is_file(),
            "BUH-002 behavior is missing: Ledger Account DocType definition does not exist",
        )

    def _chart_module(self):
        chart_path = Path(__file__).resolve().parents[2] / "ledger" / "chart.py"
        self.assertTrue(chart_path.is_file(), "BUH-002 behavior is missing: beeone_app.ledger.chart does not exist")
        module = importlib.import_module("beeone_app.ledger.chart")
        self.assertTrue(callable(getattr(module, "ensure_chart_of_accounts", None)), "ensure_chart_of_accounts is missing")
        return module

    def test_doctype_fields(self):
        data = self._json("ledger_account", "ledger_account.json")
        self.assertEqual(data["name"], "Ledger Account")
        self.assertEqual(data["module"].lower(), "ledger")
        self.assertEqual(data["autoname"], "field:code")
        self.assertTrue(data.get("is_tree"))
        self.assertEqual(data.get("nsm_parent_field"), "parent_account")
        fields = {field["fieldname"]: field for field in data["fields"]}
        expected = {
            "code": ("Data", 10, 1), "account_name": ("Data", 150, 1),
            "parent_account": ("Link", None, 0), "account_kind": ("Select", None, 1),
            "is_group": ("Check", None, 0), "off_balance": ("Check", None, 0),
            "quantity_accounting": ("Check", None, 0), "currency_accounting": ("Check", None, 0),
            "is_predefined": ("Check", None, 0), "description": ("Text", None, 0),
            "deletion_mark": ("Check", None, 0),
        }
        for name, (fieldtype, length, required) in expected.items():
            self.assertIn(name, fields)
            self.assertEqual(fields[name]["fieldtype"], fieldtype, name)
            if length is not None:
                self.assertEqual(fields[name].get("length"), length, name)
            self.assertEqual(bool(fields[name].get("reqd")), bool(required), name)
        self.assertEqual(fields["account_kind"].get("options"), "\n".join(("active", "passive", "active_passive")))
        self.assertEqual(fields["account_kind"].get("default"), "active_passive")
        self.assertTrue(fields["is_group"].get("read_only"))
        self.assertTrue(fields["is_predefined"].get("hidden"))
        self.assertTrue(fields["deletion_mark"].get("hidden"))
        self.assertTrue(data.get("show_title_field_in_link"))
        self.assertEqual(data.get("title_field"), "display_title")
        self.assertEqual(data.get("search_fields"), "code,account_name")

    def test_subconto_child_table(self):
        data = self._json("ledger_account", "ledger_account.json")
        fields = {field["fieldname"]: field for field in data["fields"]}
        self.assertEqual(fields["subconto"]["fieldtype"], "Table")
        self.assertEqual(fields["subconto"]["options"], "Ledger Account Subconto")
        child = self._json("ledger_account_subconto", "ledger_account_subconto.json")
        self.assertTrue(child.get("istable"))
        child_fields = {field["fieldname"]: field for field in child["fields"]}
        self.assertEqual(child_fields["subconto_kind"]["fieldtype"], "Link")
        self.assertEqual(child_fields["subconto_kind"]["options"], "Subconto Kind")
        self.assertTrue(child_fields["subconto_kind"].get("reqd"))
        self.assertEqual(child_fields["turnover_only"]["fieldtype"], "Check")

    def test_name_equals_code(self):
        self._assert_account_doctype_available()
        # the chart is seeded at install (BUH-031): 281 exists, 289 is free
        account = frappe.get_doc({"doctype": "Ledger Account", "code": "289", "account_name": "Test account"})
        account.insert(ignore_permissions=True)
        self.assertEqual(account.name, "289")

    def test_chart_record_created(self):
        module = self._chart_module()
        module.ensure_chart_of_accounts()
        rows = frappe.get_all("Chart of Accounts", filters={"account_doctype": "Ledger Account"}, pluck="name")
        self.assertEqual(len(rows), 1)
        doc = frappe.get_doc("Chart of Accounts", rows[0])
        expected = {
            "account_doctype": "Ledger Account", "code_field": "code",
            "parent_account_field": "parent_account", "group_field": "is_group",
            "off_balance_field": "off_balance", "quantity_accounting_field": "quantity_accounting",
            "currency_accounting_field": "currency_accounting", "subconto_table_field": "subconto",
            "subconto_type_field": "subconto_kind", "subconto_type_doctype": "Subconto Kind",
            "subconto_reference_doctype_field": "reference_doctype",
            "subconto_is_dynamic_field": "is_dynamic", "subconto_turnover_only_field": "turnover_only",
        }
        for field, value in expected.items():
            self.assertEqual(doc.get(field), value, field)

    def test_chart_record_idempotent(self):
        module = self._chart_module()
        module.ensure_chart_of_accounts()
        module.ensure_chart_of_accounts()
        self.assertEqual(frappe.db.count("Chart of Accounts", {"account_doctype": "Ledger Account"}), 1)

    def test_chart_validates(self):
        module = self._chart_module()
        module.ensure_chart_of_accounts()
        name = frappe.db.get_value("Chart of Accounts", {"account_doctype": "Ledger Account"}, "name")
        from frappe.beeone.accounting_meta import validate_chart_of_accounts
        validate_chart_of_accounts(frappe.get_doc("Chart of Accounts", name))

    def test_link_title(self):
        self._assert_account_doctype_available()
        # 361 is seeded at install (BUH-031); the free code 369 keeps the check on a new account
        title = "369 Розрахунки з вітчизняними покупцями"
        account = frappe.get_doc({"doctype": "Ledger Account", "code": "369", "account_name": "Розрахунки з вітчизняними покупцями"})
        account.insert(ignore_permissions=True)
        self.assertEqual(account.get_title(), title)
        matches = frappe.get_list("Ledger Account", filters={"code": ["like", "36%"]}, pluck="name")
        self.assertIn("369", matches)

    def test_permissions(self):
        self._assert_account_doctype_available()
        meta = frappe.get_meta("Ledger Account")
        permissions = {row.role: row for row in meta.permissions}
        self.assertTrue(permissions["Бухгалтер"].create)
        self.assertTrue(permissions["Бухгалтер"].write)
        self.assertTrue(permissions["Бухгалтер"].read)
        self.assertTrue(permissions["Адміністратор"].create)
        self.assertTrue(permissions["Адміністратор"].write)
        self.assertTrue(permissions["Керівник"].read)
        outsider = next((role for role in permissions if role not in {"Бухгалтер", "Керівник", "Адміністратор"}), None)
        if outsider:
            self.assertFalse(permissions[outsider].read)
        frappe.set_user("Administrator")
        user = frappe.get_doc({"doctype": "User", "email": "buh002-test@example.com", "first_name": "Buh002", "last_name": "Test", "roles": [{"role": "Бухгалтер"}]})
        user.insert(ignore_permissions=True)
        try:
            frappe.set_user(user.name)
            account = frappe.get_doc({"doctype": "Ledger Account", "code": "982", "account_name": "Role test"})
            account.insert()
            self.assertEqual(frappe.get_doc("Ledger Account", account.name).name, account.name)
        finally:
            # the user is removed by the rollback of the test: a user with own records cannot be deleted (KOM-159)
            frappe.set_user("Administrator")

    def test_factory(self):
        factory_module = importlib.import_module("beeone_app.tests.factories.ledger")
        factory = getattr(factory_module, "make_ledger_account", None)
        self.assertTrue(callable(factory), "BUH-002 behavior is missing: make_ledger_account factory does not exist")
        account = factory(subconto=["counterparty", "contract"])
        self.assertEqual(len(account.subconto), 2)
        self.assertEqual([row.subconto_kind for row in account.subconto], ["counterparty", "contract"])
