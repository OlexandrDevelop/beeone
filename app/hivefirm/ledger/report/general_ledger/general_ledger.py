# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-241: report structure of the «General Ledger» (Головна книга): parameters, defaults, checks and access.

Source of truth: docs/бухоблік/звіт-головна-книга.md. The calculation is BUH-242.
"""

import json

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate, today

from hivefirm.ledger.policy import organizations_with_ledger

ROLES = ("Головний бухгалтер", "Бухгалтер", "Адміністратор")
LEVEL_ACCOUNT = "Рахунок"
LEVEL_SUBACCOUNT = "Субрахунок"
ACCOUNT_LEVELS = (LEVEL_ACCOUNT, LEVEL_SUBACCOUNT)

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCESS = "Немає доступу до звіту «Головна книга»"
ORGANIZATION_REQUIRED = "Вкажіть організацію"
ORGANIZATION_NOT_ALLOWED = "Організація {0} не веде бухоблік або недоступна"
OFF_BALANCE_ACCOUNT = "Забалансовий рахунок {0} не входить до головної книги"
INVALID_LEVEL = "Невідомий рівень рахунків: {0}"


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _main_organization():
    from hivefirm.company.settings import get_setting

    return _user_default("organization") or get_setting("default_organization")


def _allowed_organizations():
    """Organizations the session user may use (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def organization_choices(on_date=None):
    """Organizations with accounting on the date that the user may see."""
    names = organizations_with_ledger(on_date or today())
    allowed = _allowed_organizations()
    return [name for name in names if allowed is None or name in allowed]


def account_choices():
    """Balance accounts (off-balance ones are not offered)."""
    return frappe.get_all("Ledger Account", filters={"off_balance": 0}, pluck="name", order_by="name")


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


@frappe.whitelist()
def get_account_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in account_choices() if txt.lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = _main_organization()
    return {
        "date_from": day.replace(month=1, day=1),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else [],
        "accounts": [],  # empty = all balance accounts
        "by_corr": 1,
        "account_level": LEVEL_ACCOUNT,
    }


def _normalize(filters):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = frappe._dict(filters or {})
    for key in ("organizations", "accounts"):
        value = filters.get(key)
        if isinstance(value, str):
            filters[key] = json.loads(value) if value.startswith("[") else [value]
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    return filters


def validate_filters(filters):
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if filters.account_level not in ACCOUNT_LEVELS:
        frappe.throw(_(INVALID_LEVEL).format(filters.account_level))
    if not filters.organizations:
        frappe.throw(_(ORGANIZATION_REQUIRED))
    allowed = organization_choices(filters.date_to)
    for organization in filters.organizations:
        if organization not in allowed:
            frappe.throw(_(ORGANIZATION_NOT_ALLOWED).format(organization))
    if filters.accounts:
        off_balance = frappe.get_all(
            "Ledger Account", filters={"name": ["in", list(filters.accounts)], "off_balance": 1}, pluck="name"
        )
        if off_balance:
            frappe.throw(_(OFF_BALANCE_ACCOUNT).format(off_balance[0]))


def execute(filters=None):
    check_access()
    filters = _normalize(filters)
    validate_filters(filters)
    return columns(filters), [], None


def columns(filters=None):
    # The calculation and the columns of the balances and turnovers are BUH-242.
    return [
        {"fieldname": "account", "label": _("Account"), "fieldtype": "Data", "width": 320},
        {"fieldname": "month", "label": _("Month"), "fieldtype": "Data", "width": 90},
    ]
