"""BUD-012 report structure: Budget vs Actual P&L.

Source of truth: docs/бюджетування/звіт-план-факт-доходів.md. Defines the filter and
column contract and the server checks of the parameters; the calculation of the rows,
variants and drill-down belong to later tasks, so execute returns no rows.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import getdate

REF_DOCTYPE = "Budget Register"
ROLES = ("Економіст", "Фінансовий директор", "Керівник")
FACT_BASIS = ("accrual", "cash")
PERIODICITY = ("scenario_step", "year", "none")
DEVIATION_VIEW = ("amount", "percent", "both")

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "scenario", "label": "Planning Scenario", "fieldtype": "Link", "options": "Planning Scenario", "reqd": 1},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit"},
    {"fieldname": "business_line", "label": "Business Line", "fieldtype": "Link", "options": "Business Line"},
    {"fieldname": "income_expense_item", "label": "Income and Expense Item", "fieldtype": "Link", "options": "Income Expense Item"},
    {"fieldname": "fact_basis", "label": "Fact Basis", "fieldtype": "Select", "options": "\n".join(FACT_BASIS), "default": "accrual", "reqd": 1},
    {"fieldname": "periodicity", "label": "Periodicity", "fieldtype": "Select", "options": "\n".join(PERIODICITY), "default": "scenario_step", "reqd": 1},
    {"fieldname": "deviation_view", "label": "Show Deviation In", "fieldtype": "Select", "options": "\n".join(DEVIATION_VIEW), "default": "both", "reqd": 1},
    {"fieldname": "threshold_percent", "label": "Only Deviation Above, %", "fieldtype": "Float", "precision": 2},
]

COLUMNS = [
    {"fieldname": "item", "label": "Income and Expense Item", "fieldtype": "Link", "options": "Income Expense Item", "width": 240},
    {"fieldname": "plan", "label": "Plan", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "actual", "label": "Actual", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "deviation", "label": "Deviation", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "deviation_percent", "label": "Deviation, %", "fieldtype": "Percent", "precision": 1, "width": 120},
    {"fieldname": "fulfillment", "label": "Fulfillment, %", "fieldtype": "Percent", "precision": 1, "width": 120},
    {"fieldname": "plan_cumulative", "label": "Cumulative Plan", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "actual_cumulative", "label": "Cumulative Actual", "fieldtype": "Currency", "precision": 2, "width": 140},
]


def get_filters():
    """Return an independent copy of the filter definitions."""
    return deepcopy(FILTERS)


def get_columns(filters=None):
    """Return an independent copy of the column definitions."""
    return deepcopy(COLUMNS)


def get_default_filters(today=None):
    """Defaults: the current year, fact by accrual, periodicity by the scenario step."""
    today = getdate(today or frappe.utils.nowdate())
    return {
        "period_from": str(today.replace(month=1, day=1)),
        "period_to": str(today.replace(month=12, day=31)),
        "fact_basis": "accrual",
        "periodicity": "scenario_step",
        "deviation_view": "both",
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

    fact_basis = filters.get("fact_basis") or FACT_BASIS[0]
    if fact_basis not in FACT_BASIS:
        frappe.throw(_("Невірний метод факту"))
    if fact_basis == "cash" and not frappe.db.get_single_value("HiveFirm Settings", "use_cash_basis_reporting"):
        frappe.throw(_("Касовий метод звітності вимкнено"))
    filters.fact_basis = fact_basis

    periodicity = filters.get("periodicity") or PERIODICITY[0]
    if periodicity not in PERIODICITY:
        frappe.throw(_("Невірна періодичність"))
    filters.periodicity = periodicity

    deviation_view = filters.get("deviation_view") or DEVIATION_VIEW[-1]
    if deviation_view not in DEVIATION_VIEW:
        frappe.throw(_("Невірний вигляд відхилення"))
    filters.deviation_view = deviation_view

    threshold = filters.get("threshold_percent")
    if threshold not in (None, ""):
        if not 0 <= float(threshold) <= 1000:
            frappe.throw(_("Поріг відхилення має бути від 0 до 1000"))


def execute(filters=None):
    """Return columns and rows; the calculation of the rows is a later task."""
    _check_access()
    filters = frappe._dict(filters or {})
    validate_filters(filters)
    return get_columns(filters), []
