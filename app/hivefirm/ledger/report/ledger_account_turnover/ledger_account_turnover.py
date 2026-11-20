# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-238: Script Report «Ledger Account Turnover» (Обороти рахунку): parameters, defaults, checks and access.

Source of truth: docs/бухоблік/звіт-обороти-рахунку.md. The calculation is BUH-239.
"""

import json

import frappe
from frappe import _
from frappe.utils import date_diff, get_first_day, get_last_day, getdate, today

from hivefirm.ledger.policy import organizations_with_ledger
from hivefirm.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as osv

ROLES = ("Бухгалтер", "Головний бухгалтер", "Керівник", "Адміністратор")

STEP_DAY = "День"
STEP_WEEK = "Тиждень"
STEP_MONTH = "Місяць"
STEP_QUARTER = "Квартал"
STEP_YEAR = "Рік"
PERIOD_STEPS = (STEP_DAY, STEP_WEEK, STEP_MONTH, STEP_QUARTER, STEP_YEAR)
MAX_DAY_SPAN = 366

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
DAY_LIMIT = "Для періодичності „День“ виберіть період до року"
NO_ACCOUNT = "Не вказано рахунок"
NO_ORGANIZATION = "Не вказано організації"
NO_LEDGER = "Організація {0} не веде бухгалтерський облік або недоступна"
NO_STEP = "Невідома періодичність: {0}"
NO_ACCESS = "Немає доступу до звіту «Обороти рахунку»"


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def organization_choices(on_date=None):
    """Organizations with accounting on the date that the user may see (as in BUH-012)."""
    return osv.organization_choices(on_date)


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = osv._main_organization()
    return {
        "date_from": getdate(f"{day.year}-01-01"),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else [],
        "account": None,
        "period_step": STEP_MONTH,
        "subconto_filters": None,
        "currency": None,
        "by_corr": 0,
    }


def prepare_filters(filters):
    """Filters with the defaults and the list of organizations normalised."""
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    if isinstance(filters.organizations, str):
        raw = filters.organizations.strip()
        filters.organizations = json.loads(raw) if raw.startswith("[") else [raw]
    return filters


def validate_filters(filters):
    if not filters.get("account"):
        frappe.throw(_(NO_ACCOUNT))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if filters.period_step not in PERIOD_STEPS:
        frappe.throw(_(NO_STEP).format(filters.period_step))
    if filters.period_step == STEP_DAY and date_diff(filters.date_to, filters.date_from) + 1 > MAX_DAY_SPAN:
        frappe.throw(_(DAY_LIMIT))
    if not filters.get("organizations"):
        frappe.throw(_(NO_ORGANIZATION))
    allowed = set(organization_choices(filters.date_to))
    for organization in filters.organizations:
        if organization not in allowed:
            frappe.throw(_(NO_LEDGER).format(organization))


def execute(filters=None):
    check_access()
    filters = prepare_filters(filters)
    validate_filters(filters)
    return get_columns(filters), get_data(filters)


def get_columns(filters=None):
    return []


def get_data(filters=None):
    """The calculation of the turnovers is BUH-239."""
    return []
