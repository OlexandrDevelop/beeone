# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-010: report structure of the «Ledger Journal» (журнал проводок).

Parameters, defaults, limits and access only; the rows and columns belong to
BUH-130/BUH-131 and the parameter behaviour to BUH-132, so ``execute`` returns
an empty data set.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, get_first_day, getdate, today

from hivefirm.ledger.policy import organizations_with_ledger

ROLES = ("Бухгалтер", "Керівник", "Адміністратор")
DEFAULT_LIMIT = 5000

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCESS = "Немає доступу до звіту «Журнал проводок»"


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


@frappe.whitelist()
def registrar_type_query(doctype, txt, searchfield, start, page_len, filters):
    check_access()
    return [(name,) for name in registrar_type_choices() if name and txt.lower() in name.lower()]


def registrar_type_choices():
    """DocTypes that have entries in the register."""
    return frappe.get_all("Ledger Entry", pluck="registrar_type", distinct=True, order_by="registrar_type")


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    day = getdate(on_date or today())
    first = get_first_day(day)
    organization = _main_organization()
    return {
        "date_from": first,
        "date_to": add_days(add_months(first, 1), -1),
        "organizations": [organization] if organization else [],
        "account_dr": [],
        "account_cr": [],
        "registrar": None,
        "registrar_type": None,
        "rule_code": None,
        "manual_only": 0,
        "subconto_value": None,
        "limit": DEFAULT_LIMIT,
    }


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def validate_filters(filters):
    """Check the period order; a filled document makes the period irrelevant."""
    if not filters.get("registrar") and getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))


def execute(filters=None):
    check_access()
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    validate_filters(filters)
    return [], []
