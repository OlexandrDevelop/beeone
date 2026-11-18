"""BUD-011 report structure: Budget vs Actual Cash.

Source of truth: docs/бюджетування/звіт-план-факт-грошей.md. Defines the filter and
column contract and the server checks of the parameters; the calculation of the rows,
variants and drill-down belong to later tasks, so execute returns no rows.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate, nowdate

REF_DOCTYPE = "Budget Register"
ROLES = ("Економіст", "Фінансовий директор", "Керівник")
ACTIVITIES = ("operating", "investing", "financing")
CASH_KINDS = ("cash", "bank")
PERIODICITY = ("scenario_step", "year", "none")

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "scenario", "label": "Planning Scenario", "fieldtype": "Link", "options": "Planning Scenario", "reqd": 1},
    {"fieldname": "cash_kind", "label": "Cash Kind", "fieldtype": "Select", "options": "\n" + "\n".join(CASH_KINDS)},
    {"fieldname": "cash_account", "label": "Cash Account", "fieldtype": "Dynamic Link", "options": "cash_kind"},
    {"fieldname": "cash_flow_item", "label": "Cash Flow Item", "fieldtype": "Link", "options": "Cash Flow Item"},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit"},
    {"fieldname": "business_line", "label": "Business Line", "fieldtype": "Link", "options": "Business Line"},
    {"fieldname": "cash_flow_activity", "label": "Cash Flow Activity", "fieldtype": "Select", "options": "\n" + "\n".join(ACTIVITIES)},
    {"fieldname": "include_transfers", "label": "Include Transfers", "fieldtype": "Check", "default": "0"},
    {"fieldname": "periodicity", "label": "Periodicity", "fieldtype": "Select", "options": "\n".join(PERIODICITY), "default": "scenario_step", "reqd": 1},
]

COLUMNS = [
    {"fieldname": "plan", "label": "Plan", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "actual", "label": "Actual", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "deviation", "label": "Deviation", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "fulfillment", "label": "Fulfillment, %", "fieldtype": "Percent", "precision": 1, "width": 120},
    {"fieldname": "balance_open", "label": "Opening Balance", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "balance_close", "label": "Closing Balance", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "net_cumulative", "label": "Cumulative Net Flow", "fieldtype": "Currency", "precision": 2, "width": 140},
]


def get_filters():
    """Return an independent copy of the filter definitions."""
    return deepcopy(FILTERS)


def get_columns(filters=None):
    """Return an independent copy of the column definitions."""
    return deepcopy(COLUMNS)


def get_default_filters(today=None):
    """Defaults: the current quarter, transfers excluded, periodicity by the scenario step."""
    today = getdate(today or nowdate())
    first_month = 3 * ((today.month - 1) // 3) + 1
    start = today.replace(month=first_month, day=1)
    end = get_last_day(start.replace(month=first_month + 2))
    return {
        "period_from": str(get_first_day(start)),
        "period_to": str(end),
        "include_transfers": 0,
        "periodicity": "scenario_step",
    }


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def validate_filters(filters):
    """Server checks of the parameters."""
    if not filters.get("period_from") or not filters.get("period_to"):
        frappe.throw(_("Вкажіть період звіту"))

    if getdate(filters.period_from) > getdate(filters.period_to):
        frappe.throw(_("Дата початку періоду пізніша за дату кінця"))

    if not filters.get("scenario"):
        frappe.throw(_("Вкажіть сценарій планування"))

    organization = filters.get("organization")
    if organization and not frappe.has_permission("Organization", "read", doc=organization):
        frappe.throw(_("Організація недоступна"))

    activity = filters.get("cash_flow_activity")
    if isinstance(activity, str):
        activity = [a for a in activity.split(",") if a]
    if activity and not set(activity) <= set(ACTIVITIES):
        frappe.throw(_("Невірний вид діяльності"))

    cash_kind = filters.get("cash_kind")
    if cash_kind and cash_kind not in CASH_KINDS:
        frappe.throw(_("Невірний тип грошових коштів"))

    periodicity = filters.get("periodicity") or PERIODICITY[0]
    if periodicity not in PERIODICITY:
        frappe.throw(_("Невірна періодичність"))
    filters.periodicity = periodicity


def execute(filters=None):
    """Return columns and rows; the calculation of the rows is a later task."""
    _check_access()
    filters = frappe._dict(filters or {})
    validate_filters(filters)
    return get_columns(filters), []
