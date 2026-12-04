# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2536: Provision Accrual is saved and posted (F-282).

Source of truth: docs/бухоблік/нарахування-резервів.md (резерв відпусток, РЕЗ-3), docs/фінанси/статті-доходів-і-витрат.md
(рахунок управлінського обліку: 60 для доходів, 70 для витрат). The controller called a missing `super().validate()`, and
the income item of the factory was put on account 70, so `make_provision_settings()` failed without `reserve_release_item`.
"""

from decimal import Decimal

import frappe

from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_business_unit, make_organization
from beeone_app.tests.factories.finance import make_income_expense_item
from beeone_app.tests.factories.ledger import make_ledger_account, make_ledger_policy, make_provision_settings

DATE = "2026-10-31"


class TestProvisionAccrualSave(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        self.organization = make_organization().name
        make_ledger_policy(organization=self.organization, period="2026-01-01")

    def test_income_item_is_on_account_60(self):
        item = make_income_expense_item(item_kind="income", expense_class=None, expense_element=None)
        code = frappe.db.get_value("Management Account", item.management_account, "code")
        self.assertEqual(code, "60")
        self.assertEqual(item.item_kind, "income")

    def test_settings_without_reserve_release_item(self):
        settings = make_provision_settings(organization=self.organization)
        self.assertTrue(settings.reserve_release_item)
        self.assertEqual(frappe.db.get_value("Income Expense Item", settings.reserve_release_item, "item_kind"), "income")

    def test_vacation_reserve_is_saved_and_posted(self):
        expense_item = make_income_expense_item()
        make_provision_settings(
            organization=self.organization,
            vacation_reserve=1,
            planned_vacation_pay_year=120000,
            planned_wage_fund_year=1200000,
            ssc_rate=22,
            vacation_expense_item=expense_item.name,
        )
        for code in ("471", "91"):
            if not frappe.db.exists("Ledger Account", code):
                make_ledger_account(code=code)
        department = make_business_unit(unit_type="department").name
        doc = frappe.get_doc({
            "doctype": "Provision Accrual",
            "organization": self.organization,
            "posting_date": DATE,
            "posting_time": "23:59:59",
            "operation_kind": "vacation",
            "rows": [{
                "expense_account": "91",
                "income_expense_item": expense_item.name,
                "department": department,
                "base_amount": 50000,
                "percent": 12.2,
                "amount": 0,
            }],
        })
        doc.insert(ignore_permissions=True)
        self.assertTrue(frappe.db.exists("Provision Accrual", doc.name))
        self.assertEqual(Decimal(str(doc.rows[0].amount)), Decimal("6100"))

        doc.submit()
        self.assertEqual(frappe.db.get_value("Provision Accrual", doc.name, "docstatus"), 1)
        entries = frappe.get_all(
            "Ledger Entry",
            filters={"registrar_type": doc.doctype, "registrar": doc.name},
            fields=["account_dr", "account_cr", "amount", "rule_code"],
        )
        self.assertEqual(len(entries), 1, entries)
        entry = entries[0]
        self.assertEqual(entry.rule_code, "РЕЗ-3")
        self.assertEqual(entry.account_dr, "91")
        self.assertEqual(entry.account_cr, "471")
        self.assertEqual(Decimal(str(entry.amount)), Decimal("6100"))

        # one document per kind and month (BUH-227): the second one is refused with a message, not a crash
        second = frappe.copy_doc(doc)
        with self.assertRaises(frappe.ValidationError) as caught:
            second.insert(ignore_permissions=True)
        self.assertIn(doc.name, str(caught.exception))
