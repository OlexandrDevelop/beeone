# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-245: parameter behaviour of the «Ledger Subconto Trial Balance» (docs/бухоблік/звіт-осв-по-субконто.md)."""

import frappe
from frappe import _
from frappe.utils import get_last_day, getdate

from beeone_app.ledger.report.ledger_subconto_trial_balance.ledger_subconto_trial_balance import (
    ACCOUNTS_REMOVED,
    accounts_with_kinds,
    as_list,
    check_access,
    narrow_accounts,
)


def _filters(filters):
    filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
    return dict(filters)


def on_levels_change(filters):
    """Narrow ``accounts`` to the accounts that have all the chosen kinds; tell about the removed ones.

    Without a selection in ``accounts`` all accounts that have the chosen kinds are meant, so nothing is removed.
    Returns (filters, removed accounts).
    """
    levels = as_list(filters.get("levels"))
    accounts = as_list(filters.get("accounts"))
    removed = []
    if accounts and levels:
        accounts, removed = narrow_accounts(levels, accounts)
    filters["accounts"] = accounts
    if removed:
        frappe.msgprint(_(ACCOUNTS_REMOVED).format(", ".join(removed)), alert=True)
    return filters, removed


@frappe.whitelist()
def on_filter_change(filters=None, name=None):
    """Filters after the user changed ``name``.

    ``date_from`` after ``date_to`` moves the end to the last day of the start month;
    ``levels`` narrows ``accounts``, removing (with a message) the accounts without all the chosen kinds.
    """
    check_access()
    filters = _filters(filters)
    removed = []
    if name == "date_from" and filters.get("date_from") and filters.get("date_to"):
        if getdate(filters["date_from"]) > getdate(filters["date_to"]):
            filters["date_to"] = str(get_last_day(filters["date_from"]))
    elif name == "levels":
        filters, removed = on_levels_change(filters)
    filters["removed_accounts"] = removed
    return filters
