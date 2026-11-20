# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-245: Script Report «Ledger Subconto Trial Balance» (ОСВ по субконто): parameters, defaults, checks and access.

Source of truth: docs/бухоблік/звіт-осв-по-субконто.md. The calculation is BUH-246.
"""

import json

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate, today

from hivefirm.ledger.policy import organizations_with_ledger
from hivefirm.ledger.report.ledger_account_trial_balance import ledger_account_trial_balance as osv

ROLES = ("Бухгалтер", "Головний бухгалтер", "Керівник", "Адміністратор")
MIN_LEVELS = 1
MAX_LEVELS = 3

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
LEVELS_COUNT = "Вкажіть від 1 до 3 видів субконто"
NO_ORGANIZATION = "Не вказано організації"
NO_LEDGER = "Організація {0} не веде бухгалтерський облік або недоступна"
ACCOUNT_WITHOUT_KINDS = "Рахунок {0} не має всіх вибраних видів субконто"
ACCOUNTS_REMOVED = "З відбору вилучено рахунки без вибраних видів субконто: {0}"
NO_ACCESS = "Немає доступу до звіту «ОСВ по субконто»"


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


def as_list(value):
    """A multi-select value (list, JSON text or comma-separated text) as a list of strings."""
    return osv._as_list(value)


def account_kinds(account):
    """Subconto kinds of the account."""
    return frappe.get_all(
        "Ledger Account Subconto",
        filters={"parent": account, "parenttype": "Ledger Account"},
        pluck="subconto_kind",
        order_by="idx asc",
    )


def accounts_with_kinds(kinds, accounts=None):
    """Accounts (of ``accounts`` or all) that have every kind of ``kinds``."""
    kinds = list(kinds or [])
    if not kinds:
        return []
    if accounts is None:
        accounts = frappe.get_all("Ledger Account", pluck="name", order_by="name")
    return [account for account in accounts if set(kinds) <= set(account_kinds(account))]


def narrow_accounts(levels, accounts=None):
    """(accounts that have all the chosen kinds, accounts removed from the selection)."""
    kept = accounts_with_kinds(levels, accounts)
    removed = [account for account in (accounts or []) if account not in kept]
    return kept, removed


@frappe.whitelist()
def get_account_choices(levels=None, txt=""):
    """Accounts the user may choose: those that have all the chosen kinds of subconto."""
    check_access()
    kinds = as_list(levels)
    if not kinds:
        return []
    return [
        {"value": name, "description": ""}
        for name in accounts_with_kinds(kinds)
        if (txt or "").lower() in name.lower()
    ]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = osv._main_organization()
    return {
        "date_from": get_first_day(day),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else [],
        "levels": [],
        "accounts": [],
        "subconto_filters": None,
        "with_accounts": 0,
        "currency": None,
        "with_quantity": 0,
    }


def prepare_filters(filters):
    """Filters with the defaults and the lists normalised."""
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    for key in ("organizations", "levels", "accounts"):
        filters[key] = as_list(filters.get(key))
    return filters


def validate_filters(filters):
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if not MIN_LEVELS <= len(filters.levels) <= MAX_LEVELS or len(set(filters.levels)) != len(filters.levels):
        frappe.throw(_(LEVELS_COUNT))
    if not filters.organizations:
        frappe.throw(_(NO_ORGANIZATION))
    allowed = set(organization_choices(filters.date_to))
    for organization in filters.organizations:
        if organization not in allowed:
            frappe.throw(_(NO_LEDGER).format(organization))
    for account in filters.accounts:
        if not set(filters.levels) <= set(account_kinds(account)):
            frappe.throw(_(ACCOUNT_WITHOUT_KINDS).format(account))


def execute(filters=None):
    check_access()
    filters = prepare_filters(filters)
    validate_filters(filters)
    return get_columns(filters), get_data(filters)


def get_columns(filters=None):
    return []


def get_data(filters=None):
    """The calculation of the balances and turnovers is BUH-246."""
    return []
