# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Tests for predefined account 206 and tolling posting rules / migration (T-2285)."""

import frappe
from beeone_app.ledger.data.accounts_class12 import ACCOUNTS_CLASS12
from beeone_app.ledger.install import install_accounts_class12
from beeone_app.patches.t2285_account_206 import execute as run_patch
from beeone_app.tests.base import HiveFirmTestCase


class TestAccount206Tolling(HiveFirmTestCase):
    def test_account_206_in_predefined_definitions(self):
        row = next((r for r in ACCOUNTS_CLASS12 if r[0] == "206"), None)
        self.assertIsNotNone(row, "Account 206 must be in ACCOUNTS_CLASS12")
        code, name, kind, flags, subconto, desc = row
        self.assertEqual(code, "206")
        self.assertEqual(kind, "active")
        self.assertIn("К", flags, "Account 206 must have quantity accounting (К)")
        self.assertIn("item", subconto)
        self.assertIn("warehouse", subconto)

    def test_account_206_installation(self):
        install_accounts_class12()
        self.assertTrue(frappe.db.exists("Ledger Account", "206"), "Ledger Account 206 must exist in DB")
        doc = frappe.get_doc("Ledger Account", "206")
        self.assertEqual(doc.account_kind, "active")
        self.assertEqual(doc.parent_account, "20")
        self.assertEqual(doc.quantity_accounting, 1)
        sub_kinds = [s.subconto_kind for s in doc.subconto]
        self.assertIn("item", sub_kinds)
        self.assertIn("warehouse", sub_kinds)

    def test_patch_migrates_209_entries_to_206(self):
        install_accounts_class12()
        # Insert test entries with 209
        entry_vn = "TEST-ENTRY-VN6"
        entry_per = "TEST-ENTRY-PER1"
        frappe.db.sql(
            """INSERT INTO `tabLedger Entry`
               (name, docstatus, creation, modified, modified_by, owner,
                posting_date, organization, rule_code, account_dr, account_cr, amount)
               VALUES (%s, 1, NOW(), NOW(), 'Administrator', 'Administrator',
                       '2026-11-20', 'org1', 'ВН-6', '209', '281', 100)
               ON CONFLICT (name) DO UPDATE SET account_dr = '209'""",
            (entry_vn,),
        )
        frappe.db.sql(
            """INSERT INTO `tabLedger Entry`
               (name, docstatus, creation, modified, modified_by, owner,
                posting_date, organization, rule_code, account_dr, account_cr, amount)
               VALUES (%s, 1, NOW(), NOW(), 'Administrator', 'Administrator',
                       '2026-11-20', 'org1', 'ПЕР-1', '23', '209', 100)
               ON CONFLICT (name) DO UPDATE SET account_cr = '209'""",
            (entry_per,),
        )
        try:
            run_patch()
            dr_acc = frappe.db.get_value("Ledger Entry", entry_vn, "account_dr")
            cr_acc = frappe.db.get_value("Ledger Entry", entry_per, "account_cr")
            self.assertEqual(dr_acc, "206")
            self.assertEqual(cr_acc, "206")
        finally:
            frappe.db.sql("""DELETE FROM `tabLedger Entry` WHERE name IN (%s, %s)""", (entry_vn, entry_per))
