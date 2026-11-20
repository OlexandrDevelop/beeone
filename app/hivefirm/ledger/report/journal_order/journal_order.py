# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-243: report structure of the «Journal Order» (журнал-ордер і відомість по рахунку).

Source of truth: docs/бухоблік/звіт-журнал-ордер.md. Parameters, defaults, period and organization
checks and access; the calculation (sections, rows, balances) belongs to BUH-244.
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, get_first_day, getdate, today

from hivefirm.ledger.policy import organizations_with_ledger

ROLES = ("Бухгалтер", "Головний бухгалтер", "Адміністратор")

PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
NO_ACCESS = "Немає доступу до звіту «Журнал-ордер і відомість по рахунку»"
ORGANIZATION_REQUIRED = "Вкажіть організацію"
ORGANIZATION_NO_LEDGER = "Організація «{0}» не веде бухоблік або недоступна"
ACCOUNT_REQUIRED = "Вкажіть рахунок"


def _as_list(value):
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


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


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


@frappe.whitelist()
def get_organization_choices(txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in organization_choices() if txt.lower() in name.lower()]


def defaults(on_date=None):
    """Default parameter values on the date (the current date when omitted)."""
    first = get_first_day(getdate(on_date or today()))
    organization = _main_organization()
    return {
        "date_from": first,
        "date_to": add_days(add_months(first, 1), -1),
        "organizations": [organization] if organization else [],
        "subconto_filters": [],
        "by_subconto": 0,
        "by_day": 0,
    }


def validate_filters(filters):
    """Period order, a chosen account, organizations that keep accounting and are allowed by RLS."""
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if not filters.get("account"):
        frappe.throw(_(ACCOUNT_REQUIRED))
    organizations = _as_list(filters.get("organizations"))
    if not organizations:
        frappe.throw(_(ORGANIZATION_REQUIRED))
    available = set(organization_choices(filters.date_to))
    for name in organizations:
        if name not in available:
            frappe.throw(_(ORGANIZATION_NO_LEDGER).format(name))


def prepare(filters):
    check_access()
    filters = frappe._dict(filters or {})
    if isinstance(filters.get("organizations"), str) and filters.organizations.startswith("["):
        filters.organizations = frappe.parse_json(filters.organizations)
    for key, value in defaults().items():
        if filters.get(key) in (None, "", []):
            filters[key] = value
    for key in ("by_subconto", "by_day"):
        filters[key] = int(filters.get(key) or 0)
    validate_filters(filters)
    return filters


def get_columns(filters=None):
    by_group = filters and (int(filters.get("by_subconto") or 0) or int(filters.get("by_day") or 0))
    columns = []
    if by_group:
        columns.append({"fieldname": "group_value", "label": _("Subconto / Date"), "fieldtype": "Data", "width": 220})
    columns += [
        {"fieldname": "corr_account", "label": _("Correspondent Account"), "fieldtype": "Data", "width": 260},
        {"fieldname": "amount", "label": _("Amount"), "fieldtype": "Currency", "precision": 2, "width": 140},
        {"fieldname": "opening", "label": _("Opening Balance"), "fieldtype": "Currency", "precision": 2, "width": 140},
        {"fieldname": "closing", "label": _("Closing Balance"), "fieldtype": "Currency", "precision": 2, "width": 140},
    ]
    return columns


def execute(filters=None):
    filters = prepare(filters)
    # the sections and amounts are calculated by BUH-244
    return get_columns(filters), []
