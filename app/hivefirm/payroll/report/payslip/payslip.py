"""Script Report «Payslip» (ZAR-087): skeleton with parameters, variants and rights.

Source: docs/зарплата/звіт-розрахунковий-листок.md. Parameter behaviour is ZAR-088, the data ZAR-089,
the layout and print ZAR-090; until then `execute` returns the columns and no rows.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import add_months, get_first_day, getdate, nowdate

REPORT = "Payslip"
REPORT_ROLES = ("Кадровик", "Бухгалтер")
SELF_ROLE = "Співробітник"
VIEW_SALARY_RIGHT = "Бачити зарплату"

EMPLOYEE_SHEET = "Листок співробітника"
UNIT_SHEETS = "Листки підрозділу"
SELF_SERVICE = "Листок для співробітника (самообслуговування)"
VARIANTS = (EMPLOYEE_SHEET, UNIT_SHEETS, SELF_SERVICE)
DEFAULT_VARIANT = EMPLOYEE_SHEET

# The grouping is fixed: the user cannot change it. Sections of a sheet, in order.
SECTIONS = ("accrued", "withheld", "employer_contribution", "settlements")
SECTION_LABELS = {
    "accrued": "Нараховано",
    "withheld": "Утримано",
    "employer_contribution": "Внески роботодавця",
    "settlements": "Розрахунки",
}
GROUPING = {name: list(SECTIONS) for name in VARIANTS}
# a variant presets the parameters; the self-service sheet never shows employer contributions
VARIANT_PRESETS = {
    EMPLOYEE_SHEET: {},
    UNIT_SHEETS: {"employee": None},
    SELF_SERVICE: {"show_contributions": 0},
}

FILTERS = [
    {"fieldname": "pay_period", "label": "Pay Period", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization", "reqd": 1},
    {"fieldname": "employee", "label": "Employee", "fieldtype": "Link", "options": "Employee"},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit"},
    {"fieldname": "show_contributions", "label": "Show Employer Contributions", "fieldtype": "Check", "default": "0"},
    {
        "fieldname": "variant",
        "label": "Report Variant",
        "fieldtype": "Select",
        "options": "\n" + "\n".join(VARIANTS),
    },
]


def get_filters():
    return deepcopy(FILTERS)


def default_pay_period(today=None):
    """First day of the previous month."""
    return str(get_first_day(add_months(getdate(today or nowdate()), -1)))


def default_organization():
    """The main organization of the user (User Default), else the default organization setting."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from hivefirm.company.settings import get_setting

    return get_setting("default_organization")


def get_default_filters(today=None):
    return {"pay_period": default_pay_period(today), "organization": default_organization(), "show_contributions": 0}


def can_view_salary(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or VIEW_SALARY_RIGHT in frappe.get_roles(user)


def is_self_service(user=None):
    """A user with only the role «Співробітник» (no HR / accounting role) sees the own sheet only."""
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return SELF_ROLE in roles and not roles & set(REPORT_ROLES)


def available_variants(user=None):
    return [SELF_SERVICE] if is_self_service(user) else list(VARIANTS)


def apply_variant(filters, user=None):
    """Preset `filters` by the variant; the self-service role is always held to its own variant."""
    filters = frappe._dict(filters or {})
    variant = filters.get("variant") or DEFAULT_VARIANT
    if variant not in VARIANTS:
        frappe.throw(_("Невідомий варіант звіту: {0}").format(variant))
    if is_self_service(user):
        variant = SELF_SERVICE
    filters.variant = variant
    filters.update(VARIANT_PRESETS[variant])
    filters.group_by = list(GROUPING[variant])
    if not can_view_salary(user):
        filters.show_contributions = 0
    return filters


def check_access(user=None):
    user = user or frappe.session.user
    if user == "Administrator":
        return
    if not set(frappe.get_roles(user)) & set(REPORT_ROLES + (SELF_ROLE,)):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def get_columns():
    return [
        {"fieldname": "earning_kind", "label": "Kind", "fieldtype": "Link", "options": "Earning Deduction Kind", "width": 220},
        {"fieldname": "qty", "label": "Quantity", "fieldtype": "Float", "precision": 3, "width": 100},
        {"fieldname": "base_amount", "label": "Base", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "amount", "label": "Amount", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "balance_open", "label": "Opening Debt", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "net_accrued", "label": "Net Accrued", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "paid", "label": "Paid", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "balance_close", "label": "Closing Debt", "fieldtype": "Currency", "precision": 2, "width": 120},
    ]


def execute(filters=None):
    """(columns, data); the data stays empty until ZAR-089, the parameter behaviour is ZAR-088."""
    check_access()
    apply_variant(filters)
    return get_columns(), []
