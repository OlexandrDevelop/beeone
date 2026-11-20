# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-236: «Ledger Account Analysis» (Аналіз рахунку): parameters, defaults and access (docs/бухоблік/звіт-аналіз-рахунку.md).

The calculation is BUH-237; here ``execute`` only checks access and the parameters.
"""

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate, today

from hivefirm.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance import (
    _keeps,
    _main_organization,
    organization_choices,
)

REPORT = "Ledger Account Analysis"
ROLES = ("Бухгалтер", "Головний бухгалтер", "Керівник", "Адміністратор")

CORR_ACCOUNT = "Рахунок"
CORR_SUBACCOUNT = "Субрахунок"
CORR_LEVELS = (CORR_ACCOUNT, CORR_SUBACCOUNT)
STEP_NONE = "Немає"
STEP_MONTH = "Місяць"
STEP_QUARTER = "Квартал"
PERIOD_STEPS = (STEP_NONE, STEP_MONTH, STEP_QUARTER)

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCOUNT = "Не вказано рахунок"
NO_ORGANIZATION = "Не вказано організації"
NO_CURRENCY = "Рахунок {0} не веде валютний облік"
ORGANIZATION_NOT_ALLOWED = "Організація {0} не веде бухгалтерський облік або недоступна"
BAD_CORR_LEVEL = "Недопустимий рівень кореспондуючих рахунків: {0}"
BAD_PERIOD_STEP = "Недопустимий крок періоду: {0}"
NO_ACCESS = "Немає доступу до звіту «Аналіз рахунку»"


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


@frappe.whitelist()
def get_organization_choices(txt=""):
    """Organizations with accounting that the user may see."""
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if (txt or "").lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = _main_organization()
    return {
        "date_from": get_first_day(day),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else [],
        "account": None,
        "subconto_filters": None,
        "currency": None,
        "corr_level": CORR_SUBACCOUNT,
        "period_step": STEP_NONE,
    }


def apply_defaults(filters, on_date=None):
    for key, value in defaults(on_date).items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    return filters


def validate_filters(filters):
    if not filters.get("account"):
        frappe.throw(_(NO_ACCOUNT))
    organizations = filters.get("organizations")
    if isinstance(organizations, str):
        organizations = frappe.parse_json(organizations) if organizations.strip().startswith("[") else [organizations]
    if not organizations:
        frappe.throw(_(NO_ORGANIZATION))
    allowed = organization_choices(getdate(filters.date_to))
    for organization in organizations:
        if organization not in allowed:
            frappe.throw(_(ORGANIZATION_NOT_ALLOWED).format(organization), frappe.PermissionError)
    filters.organizations = list(organizations)
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if filters.corr_level not in CORR_LEVELS:
        frappe.throw(_(BAD_CORR_LEVEL).format(filters.corr_level))
    if filters.period_step not in PERIOD_STEPS:
        frappe.throw(_(BAD_PERIOD_STEP).format(filters.period_step))
    if filters.get("currency") and not _keeps(filters.account, "currency_accounting"):
        frappe.throw(_(NO_CURRENCY).format(filters.account))


def execute(filters=None):
    check_access()
    filters = frappe._dict(filters or {})
    apply_defaults(filters)
    validate_filters(filters)
    return get_columns(filters), [], None


def get_columns(filters=None):
    """The columns are given by BUH-237."""
    return []
