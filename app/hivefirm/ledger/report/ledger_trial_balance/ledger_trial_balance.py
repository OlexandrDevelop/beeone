# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-012: report structure of the «Ledger Trial Balance» (ОСВ).

Parameters, defaults, period presets and access only; the parameter behaviour
belongs to BUH-138 and the calculation to BUH-139…142, so ``execute`` returns
an empty data set.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, get_first_day, get_last_day, getdate, today

from hivefirm.ledger.policy import organizations_with_ledger

ROLES = ("Бухгалтер", "Керівник", "Адміністратор")
DETAIL_ACCOUNTS = "Рахунки"
DETAIL_SUBACCOUNTS = "Рахунки і субрахунки"
DETAIL_LEVELS = (DETAIL_ACCOUNTS, DETAIL_SUBACCOUNTS)

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCESS = "Немає доступу до звіту «Оборотно-сальдова відомість»"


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
def department_query(doctype, txt, searchfield, start, page_len, filters):
    """Business Units of the type «Підрозділ» for the subconto filter."""
    check_access()
    return frappe.get_all(
        "Business Unit",
        filters={"unit_type": "department", "name": ["like", f"%{txt}%"]},
        as_list=True,
        limit_start=start,
        limit_page_length=page_len,
    )


def period_presets(on_date=None):
    """Quick period choices on the date: month, quarter, year, year to date."""
    day = getdate(on_date or today())
    quarter_first = day.replace(month=3 * ((day.month - 1) // 3) + 1, day=1)
    year_first = day.replace(month=1, day=1)
    return {
        "month": (get_first_day(day), get_last_day(day)),
        "quarter": (quarter_first, add_days(add_months(quarter_first, 3), -1)),
        "year": (year_first, day.replace(month=12, day=31)),
        "year_to_date": (year_first, day),
    }


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    first, last = period_presets(on_date)["month"]
    organization = _main_organization()
    return {
        "date_from": first,
        "date_to": last,
        "organizations": [organization] if organization else [],
        "detail_level": DETAIL_SUBACCOUNTS,
        "expanded_balance": 1,
        "off_balance": 0,
        "by_currency": 0,
        "with_quantity": 0,
        "accounts": [],
        "hide_empty": 1,
        "department": None,
    }


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def validate_filters(filters):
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
