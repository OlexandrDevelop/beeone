"""T-2785: перевірки повного демонабору на окремому підготовленому сайті."""

import unittest

import frappe

from beeone_app.company.first_run import DEMO_TAG
from beeone_app.company.demo_data.coverage import inventory


class TestDemoCoverage(unittest.TestCase):
    def test_inventory_lists_all_business_objects(self):
        rows = inventory()
        self.assertGreater(len(rows), 200)
        self.assertEqual(len(rows), len({r['doctype'] for r in rows}))
        self.assertTrue(all(r['status'] in {'data', 'service', 'missing', 'derived'} for r in rows))

    def test_core_demo_scenarios_are_populated(self):
        if not frappe.db.exists('Organization', {'_user_tags': ['like', f'%{DEMO_TAG}%']}):
            self.skipTest('Ця перевірка виконується на окремому сайті після генерації medium')
        for dt, minimum in {'Customer Order': 20, 'Supplier Order': 10, 'Cash Payment': 10,
                'Cash Receipt': 10, 'Employee': 12, 'Vacation': 10, 'Payroll Statement': 10,
                'Lead': 10, 'Contact Person': 5, 'Fixed Asset': 5, 'Loan': 5, 'Asset Revaluation': 1,
                'Leased Asset Receipt': 5, 'Rent Accrual': 5, 'Depreciation': 1,
                'Time Sheet Entry': 10, 'Piecework Order': 10, 'Other Expenses': 10,
                'Payment Order': 10, 'Card Payment': 10}.items():
            with self.subTest(doctype=dt):
                self.assertGreaterEqual(frappe.db.count(dt), minimum)
        self.assertGreaterEqual(frappe.db.count('Item', {'is_group': 0, 'item_type': 'stock'}), 50)
        self.assertGreaterEqual(frappe.db.count('Item', {'is_group': 1}), 9)
        parent = frappe.qb.DocType('Item')
        self.assertTrue(frappe.qb.from_(parent).select(parent.name).where(
            (parent.is_group == 0) & parent.parent_item.notnull()).limit(1).run())

    def test_demo_has_no_real_fiscal_provider(self):
        devices = frappe.get_all('Fiscal Device Setting', filters={'_user_tags': ['like', f'%{DEMO_TAG}%']},
            fields=['provider', 'test_mode'])
        self.assertTrue(all(d.provider == 'emulator' and d.test_mode for d in devices))

    def test_loans_use_posting_accounts(self):
        for account in frappe.get_all('Loan', pluck='ledger_account'):
            self.assertFalse(frappe.db.get_value('Ledger Account', account, 'is_group'))

    def test_asset_examples_validate_through_their_controllers(self):
        if not frappe.db.exists('Organization', {'_user_tags': ['like', f'%{DEMO_TAG}%']}):
            self.skipTest('Потрібен окремий сайт із демонабором medium')
        for dt in ('Asset Revaluation', 'Leased Asset Receipt', 'Leased Asset Return', 'Rent Accrual'):
            with self.subTest(doctype=dt):
                name=frappe.db.get_value(dt, {}, 'name')
                self.assertIsNotNone(name)
                frappe.get_doc(dt,name).validate()
