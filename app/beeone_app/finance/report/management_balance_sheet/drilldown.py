"""FIN-305 drill-down and presentation helpers of the management balance sheet.

An account row opens the Trial Balance of the account for the month of the balance date; a subconto row opens
the Management Entry list of the subconto from the first day of that month to the balance date.
"""

import json

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, getdate

from beeone_app.finance.report.management_balance_sheet.layout import ENTRY, NO_SUBCONTO

TRIAL_BALANCE = "Trial Balance"
ZERO_TOLERANCE = 0.005
WIDE_VIEWPORT = "wide"
NARROW_VIEWPORT = "narrow"


def control_color(value):
    """Colour of the «Актив − Пасив» row: green when equal (|difference| < 0.005), red otherwise."""
    return "green" if abs(flt(value)) < ZERO_TOLERANCE else "red"


def side_by_side(viewport=WIDE_VIEWPORT):
    """Asset and liability sections stand side by side in a wide window, one after another in a narrow one."""
    return viewport != NARROW_VIEWPORT


def _period(filters):
    as_of = getdate(filters.get("as_of_date"))
    return get_first_day(as_of), as_of


def _row_parts(row_key):
    """(account, subconto) of a row key: an account code, or {account, label | subconto} of a subconto row."""
    if isinstance(row_key, str):
        try:
            parsed = json.loads(row_key)
        except ValueError:
            return row_key, None
        row_key = parsed if isinstance(parsed, dict) else row_key
    if isinstance(row_key, dict):
        subconto = row_key.get("subconto") or (row_key.get("label") if row_key.get("is_subconto") else None)
        return row_key.get("account"), subconto
    return row_key, None


def _check_access(filters):
    from beeone_app.finance.report.management_balance_sheet.management_balance_sheet import _allowed_organizations

    if not frappe.has_permission(ENTRY, "read"):
        frappe.throw(_("Недостатньо прав"), frappe.PermissionError)
    organizations = _allowed_organizations()
    organization = filters.get("organization")
    if organization and organizations is not None and organization not in organizations:
        frappe.throw(_("Немає доступу до організації {0}").format(organization), frappe.PermissionError)
    return organizations


@frappe.whitelist()
def drilldown(row_key, filters):
    """Target of a double click on a row: the Trial Balance for an account, Management Entry for a subconto."""
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = frappe._dict(filters or {})
    organizations = _check_access(filters)
    account, subconto = _row_parts(row_key)
    if not account:
        return None
    period_from, period_to = _period(filters)

    if not subconto or subconto == _(NO_SUBCONTO):
        target = {
            "report": TRIAL_BALANCE,
            "filters": {
                "account": account,
                "period_from": str(period_from),
                "period_to": str(period_to),
            },
        }
        if filters.get("organization"):
            target["filters"]["organization"] = filters.organization
        return target

    entry_filters = {"posting_date": ["between", [str(period_from), str(period_to)]]}
    if filters.get("organization"):
        entry_filters["organization"] = filters.organization
    elif organizations is not None:
        entry_filters["organization"] = ["in", organizations or [""]]
    return {
        "doctype": ENTRY,
        "account": account,
        "subconto": subconto,
        "filters": entry_filters,
        "entries": entries_of_subconto(account, subconto, entry_filters),
    }


def entries_of_subconto(account, subconto, entry_filters):
    """Names of the Management Entry rows of the account where the subconto stands in a debit or credit side."""
    names = set()
    for side in ("debit", "credit"):
        names.update(
            frappe.get_all(
                ENTRY,
                filters={**entry_filters, f"{side}_account": account, f"subconto_{side}_1": subconto},
                pluck="name",
            )
        )
    return sorted(names)
