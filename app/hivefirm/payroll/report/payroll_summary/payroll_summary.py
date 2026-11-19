"""Script Report «Payroll Summary» (ZAR-091): skeleton with parameters, grouping, variants and rights.

Source: docs/зарплата/звіт-зведення-нарахувань.md. Register reading, figures and totals are ZAR-092...ZAR-095.
"""

import frappe
from frappe import _
from frappe.utils import add_months, get_first_day, get_last_day, getdate, nowdate

VIEW_RIGHT = "Бачити зарплату"
REPORT_ROLES = ("Бухгалтер", "Керівник")

SOURCES = ("Payroll Register", "Payroll Settlements", "Planned Earnings")
EARNING_CLASSES = ("accrual", "deduction", "employer_contribution")

# grouping dimensions the user may put in any order (the document: Вид → Підрозділ, plus business line and order)
DIMENSIONS = ("department", "employee", "earning_kind", "business_line", "production_order")
DEFAULT_GROUP_BY = ("department", "employee", "earning_kind")

BY_DEPARTMENTS = "Фонд оплати праці по підрозділах"
BY_EMPLOYEES = "Зведення по співробітниках"
TAXES = "Податки з зарплати"
PLAN_FACT = "План-факт фонду оплати праці"
DEFAULT_VARIANT = BY_DEPARTMENTS

# `months` — the columns of the months of the period
VARIANTS = {
    BY_DEPARTMENTS: {
        "group_by": ["department", "earning_kind"],
        "columns": ["months", "accrued", "employer_contribution", "total_cost"],
    },
    BY_EMPLOYEES: {"group_by": ["employee", "earning_kind"], "columns": ["accrued", "withheld", "net"]},
    TAXES: {"group_by": ["earning_kind"], "columns": ["months", "withheld", "employer_contribution"], "taxes_only": True},
    PLAN_FACT: {
        "group_by": ["department"],
        "columns": ["planned", "accrued", "plan_deviation"],
        "filters": {"compare_planned": 1},
    },
}

# plan_deviation highlight thresholds, % (the document: constants of the report)
DEVIATION_YELLOW = 10
DEVIATION_RED = 20


def default_period(today=None):
    """The current year up to the end of the previous month (January: the month itself, so the period is not empty)."""
    today = getdate(today or nowdate())
    end = get_last_day(add_months(today, -1)) if today.month > 1 else get_last_day(today)
    return [str(today.replace(month=1, day=1)), str(end)]


def default_organization():
    """The main organization of the user (User Default), else the default organization setting."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from hivefirm.company.settings import get_setting

    return get_setting("default_organization")


def check_access():
    """The report opens only with the right «Бачити зарплату» (and one of the report roles)."""
    roles = set(frappe.get_roles())
    if "Administrator" in roles:
        return
    if VIEW_RIGHT not in roles or not roles.intersection(REPORT_ROLES):
        frappe.throw(_("Недостатньо прав для перегляду зарплати"), frappe.PermissionError)


def period_bounds(filters):
    """(first day of the first month, last day of the last month) of the `period`; `to` ≥ `from`."""
    period = filters.get("period")
    if isinstance(period, str):
        period = frappe.parse_json(period) if period.startswith("[") else period.split(",")
    if not period or len(period) != 2 or not all(period):
        frappe.throw(_("Вкажіть період"))
    start, end = getdate(period[0]), getdate(period[1])
    if end < start:
        frappe.throw(_("Кінець періоду раніше за початок"))
    return get_first_day(start), get_last_day(end)


def get_columns():
    """Placeholder columns until the figures are implemented (ZAR-093)."""
    return [
        {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit", "width": 160},
        {"fieldname": "employee", "label": "Employee", "fieldtype": "Link", "options": "Employee", "width": 200},
        {"fieldname": "earning_kind", "label": "Earning Or Deduction Kind", "fieldtype": "Link", "options": "Earning Deduction Kind", "width": 200},
    ]


def execute(filters=None):
    """(columns, data); the access and the period are checked, the data stays empty until ZAR-092..."""
    check_access()
    filters = frappe._dict(filters or {})
    period_bounds(filters)
    return get_columns(), []
