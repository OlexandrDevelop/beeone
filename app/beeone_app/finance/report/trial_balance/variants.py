"""Report variants of the Trial Balance (FIN-342): «За рахунками», «З субконто», «По одному рахунку»,
«Розрахунки з контрагентами». A variant is the filter ``variant``; it presets the parameters."""

import frappe
from frappe import _

BY_ACCOUNTS = "За рахунками"
WITH_SUBCONTO = "З субконто"
SINGLE_ACCOUNT = "По одному рахунку"
SETTLEMENTS = "Розрахунки з контрагентами"

SETTLEMENT_CODES = ("30", "31")


def _settlement_accounts():
    """Sub-accounts (not groups, not marked for deletion) of the groups 30 and 31, by code."""
    names = []
    for code in SETTLEMENT_CODES:
        names += frappe.get_all(
            "Management Account",
            filters=[
                ["is_group", "=", 0],
                ["deletion_mark", "=", 0],
                ["code", "like", f"{code}.%"],
            ],
            order_by="code",
            pluck="name",
            limit_page_length=0,
        )
        names += frappe.get_all(
            "Management Account",
            filters={"is_group": 0, "deletion_mark": 0, "code": code},
            pluck="name",
            limit_page_length=0,
        )
    return names


def apply(filters):
    """Preset `filters` (a frappe._dict) by the chosen variant; returns the same dict."""
    variant = filters.get("variant")
    if not variant:
        return filters
    if variant == BY_ACCOUNTS:
        filters.subconto_levels = "0"
    elif variant == WITH_SUBCONTO:
        filters.subconto_levels = "1"
    elif variant == SINGLE_ACCOUNT:
        if not filters.get("account"):
            frappe.throw(_("Вкажіть рахунок"))
        filters.subconto_levels = filters.get("subconto_levels") or "3"
    elif variant == SETTLEMENTS:
        # counterparty (subconto 1) -> contract (subconto 2), without the settlement document
        filters.subconto_levels = "2"
        filters.accounts = _settlement_accounts()
        filters.preset_accounts = 1
        filters.account = None
    else:
        frappe.throw(_("Невідомий варіант звіту: {0}").format(variant))
    return filters
