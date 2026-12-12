# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2832: the sign «Required» of the subconto of an account, on existing sites.

Source of truth: docs/бухоблік/план-рахунків.md («Обов'язкові субконто»).

- the new column `is_required` of «Ledger Account Subconto» is created by the reload (default 0, the rows stay);
- the chart of accounts gets the mapping `subconto_required_field`;
- the subconto of 20x/28x (item, warehouse), 36x/37x/63x/68x (counterparty), 66x (employee) are flagged; a row already
  flagged or unflagged by a user is only ever flagged, never unflagged.
The entries already written are not touched: the check works at writing a rule entry only. A repeated run changes nothing.
"""

import frappe


def execute():
    if not frappe.db.exists("DocType", "Ledger Account"):
        return
    frappe.reload_doc("beeone_core", "doctype", "chart_of_accounts")
    frappe.reload_doc("ledger", "doctype", "ledger_account_subconto")
    from beeone_app.ledger.chart import ensure_chart_of_accounts
    from beeone_app.ledger.install import mark_required_subconto

    ensure_chart_of_accounts()
    mark_required_subconto()
