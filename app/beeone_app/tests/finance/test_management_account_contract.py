# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract and migration tests for FIN-017 Management Account."""
import frappe
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.finance import make_management_account
from beeone_app.patches.t1008_management_account_contract import execute


class TestManagementAccountContract(HiveFirmTestCase):
    def test_code_format_and_parent_prefix(self):
        # 20/20.1 and 30.1 are predefined (ensure_management_accounts): free codes keep the check about the prefix
        parent = make_management_account(code="95", title="Запаси", is_group=1, account_type="active")
        child = make_management_account(code="95.1", title="Запаси на складах", parent_account=parent.name, account_type="active")
        self.assertEqual(child.code, "95.1")

        with self.assertRaises(frappe.ValidationError):
            make_management_account(code="96.1", title="Неправильний код", parent_account=parent.name, account_type="active")

    def test_account_type_result_allowed(self):
        acc = make_management_account(code="60.1", title="Доходи від продажу", account_type="result")
        self.assertEqual(acc.account_type, "result")

    def test_migration_preserves_legacy_columns(self):
        acc = make_management_account(code="99.8", title="Міграційний рахунок", account_type="active")
        # Add legacy columns if not present
        for col in ["currency_tracking", "quantity_tracking"]:
            frappe.db.sql(f'ALTER TABLE "tabManagement Account" ADD COLUMN IF NOT EXISTS "{col}" smallint DEFAULT 0')
        frappe.db.set_value("Management Account", acc.name, {"currency_tracking": 1, "quantity_tracking": 1, "currency_accounting": 0, "quantity_accounting": 0}, update_modified=False)
        frappe.client_cache.delete_value("table_columns::tabManagement Account")

        execute()

        doc = frappe.get_doc("Management Account", acc.name)
        self.assertEqual(doc.currency_accounting, 1)
        self.assertEqual(doc.quantity_accounting, 1)

    def test_permissions(self):
        acc = make_management_account(code="99.7", title="Рахунок прав", account_type="active")
        for role in ["Адміністратор", "Бухгалтер-обліковець", "Керівник"]:
            with self.subTest(role=role):
                with self.as_user([role]):
                    doc = frappe.get_doc("Management Account", acc.name)
                    doc.check_permission("read")
                    doc.check_permission("write")

        for role in ["Менеджер з продажу", "Закупівельник"]:
            with self.subTest(role=role):
                with self.as_user([role]):
                    doc = frappe.get_doc("Management Account", acc.name)
                    doc.check_permission("read")
                    with self.assertRaises(frappe.PermissionError):
                        doc.check_permission("write")
