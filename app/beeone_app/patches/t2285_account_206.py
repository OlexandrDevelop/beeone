# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Add predefined account 206 and migrate existing 209 tolling entries (T-2285)."""

import frappe
from beeone_app.ledger.install import install_accounts_class12


def execute():
    # 1. Ensure account 206 exists
    install_accounts_class12()

    # 2. Migrate existing Ledger Entry records for ВН-6 and ПЕР-1 from 209 to 206
    if frappe.db.table_exists("Ledger Entry"):
        frappe.db.sql(
            """UPDATE `tabLedger Entry`
               SET account_dr = '206'
               WHERE rule_code = 'ВН-6' AND account_dr = '209'"""
        )
        frappe.db.sql(
            """UPDATE `tabLedger Entry`
               SET account_cr = '206'
               WHERE rule_code = 'ПЕР-1' AND account_cr = '209'"""
        )
