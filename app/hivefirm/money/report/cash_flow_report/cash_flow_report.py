"""GRO-020 report structure: Cash Flow Report (direct method).

Calculation of the rows belongs to GRO-315, parameter dependencies to GRO-314,
variants and drill-down to GRO-316; this module defines the filter, column and
variant contract and the server checks of the parameters only.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate, nowdate

REF_DOCTYPE = "Cash Balance"
ROLES = ("Бухгалтер-обліковець", "Керівник")
ACTIVITIES = ("operating", "investing", "financing")
CASH_KINDS = ("cash", "bank")
CASH_ACCOUNT_DOCTYPES = {"cash": "Cash Box", "bank": "Bank Account"}

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "cash_kind", "label": "Cash Kind", "fieldtype": "Select", "options": "\n" + "\n".join(CASH_KINDS)},
    {"fieldname": "cash_account", "label": "Cash Account", "fieldtype": "Dynamic Link", "options": "cash_kind"},
    {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "options": "Counterparty"},
    {"fieldname": "cash_flow_item", "label": "Cash Flow Item", "fieldtype": "Link", "options": "Cash Flow Item"},
    {"fieldname": "cash_flow_activity", "label": "Cash Flow Activity", "fieldtype": "Select", "options": "\n" + "\n".join(ACTIVITIES)},
    {"fieldname": "include_transfers", "label": "Include Transfers", "fieldtype": "Check", "default": "0"},
]

COLUMNS = [
    {"fieldname": "receipt", "label": "Receipt", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "payment", "label": "Payment", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "net", "label": "Net Flow", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "opening", "label": "Opening Balance", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "closing", "label": "Closing Balance", "fieldtype": "Currency", "precision": 2, "width": 140},
]


def get_filters():
    """Return an independent copy of the filter definitions."""
    return deepcopy(FILTERS)


def get_columns(filters=None):
    """Return an independent copy of the column definitions."""
    return deepcopy(COLUMNS)


def get_default_filters(today=None):
    """Defaults: the current month, transfers excluded."""
    today = getdate(today or nowdate())
    return {
        "period_from": str(get_first_day(today)),
        "period_to": str(get_last_day(today)),
        "include_transfers": 0,
    }


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def expand_item_group(item):
    """A group of cash flow items stands for all its descendant items."""
    if not item:
        return []
    if not frappe.db.get_value("Cash Flow Item", item, "is_group"):
        return [item]
    result, queue = [], [item]
    while queue:
        children = frappe.get_all(
            "Cash Flow Item", filters={"parent_item": ["in", queue]}, fields=["name", "is_group"]
        )
        queue = [c.name for c in children if c.is_group]
        result.extend(c.name for c in children if not c.is_group)
    return result


def validate_filters(filters):
    """Server checks of the parameters (GRO-020)."""
    if not filters.get("period_from") or not filters.get("period_to"):
        frappe.throw(_("Вкажіть період звіту"))

    if getdate(filters.period_from) > getdate(filters.period_to):
        frappe.throw(_("Дата початку періоду пізніша за дату кінця"))

    organization = filters.get("organization")
    if organization and not frappe.has_permission("Organization", "read", doc=organization):
        frappe.throw(_("Організація недоступна"))

    activity = filters.get("cash_flow_activity")
    if activity and activity not in ACTIVITIES:
        frappe.throw(_("Невірний вид діяльності"))

    cash_kind = filters.get("cash_kind")
    if cash_kind and cash_kind not in CASH_KINDS:
        frappe.throw(_("Невірний тип грошових коштів"))

    filters.cash_flow_items = expand_item_group(filters.get("cash_flow_item"))


def execute(filters=None):
    """Return columns and rows; the calculation belongs to GRO-315."""
    _check_access()
    filters = frappe._dict(filters or {})
    validate_filters(filters)
    return get_columns(filters), []
