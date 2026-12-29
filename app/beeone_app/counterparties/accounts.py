# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Counterparty bank accounts (KNT-025).

Source of truth: docs/контрагенти/контрагенти.md, "Поведінка полів › Основний банківський рахунок".
"""

import frappe


def on_account_added(account, method=None):
    """The first bank account of a counterparty becomes its main account while the field is empty."""
    if account.get("owner_type") != "counterparty" or not account.get("owner"):
        return
    if frappe.db.get_value("Counterparty", account.owner, "main_bank_account"):
        return
    frappe.db.set_value("Counterparty", account.owner, "main_bank_account", account.name, update_modified=False)  # an open card stays savable
