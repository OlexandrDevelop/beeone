# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-013: report structure of the «Ledger Account Trial Balance» (ОСВ по рахунку).

Parameters, defaults and access only; the parameter behaviour and the
calculation belong to later tasks, so ``execute`` returns an empty data set.
"""

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate, today

from hivefirm.ledger.policy import organizations_with_ledger

ROLES = ("Бухгалтер", "Керівник", "Адміністратор")
LEVEL_SUBACCOUNTS = "Субрахунки"
LEVEL_CURRENCY = "Валюта"

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCOUNT = "Не вказано рахунок"
NO_ACCESS = "Немає доступу до звіту «Оборотно-сальдова відомість по рахунку»"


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


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = _main_organization()
    return {
        "date_from": get_first_day(day),
        "date_to": get_last_day(day),
        "organizations": [organization] if organization else [],
        "account": None,
        "levels": [],
        "subconto_filters": None,
        "currency": None,
        "with_quantity": 0,
        "by_corr": 0,
    }


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def validate_filters(filters):
    if not filters.get("account"):
        frappe.throw(_(NO_ACCOUNT))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))


def execute(filters=None):
    check_access()
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    validate_filters(filters)
    return [], []
