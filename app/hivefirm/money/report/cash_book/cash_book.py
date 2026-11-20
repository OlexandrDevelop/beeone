# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-350: report structure of the «Cash Book» (Касова книга): parameters, defaults, checks and access.

Source of truth: docs/гроші/звіт-касова-книга.md. The sheets, columns and variants are GRO-351, the print form is GRO-352.
"""

import json

import frappe
from frappe import _
from frappe.utils import getdate, today

ROLES = ("Касир", "Бухгалтер", "Адміністратор")
PART_CASHIER = "Звіт касира"
PART_INSERT = "Вкладний аркуш"
PART_BOTH = "Обидва"
PARTS = (PART_CASHIER, PART_INSERT, PART_BOTH)

NO_ACCESS = "Немає доступу до звіту «Касова книга»"
PERIOD_ORDER = "Початок періоду не може бути пізніше за кінець періоду"
PARAMETER_REQUIRED = "Вкажіть параметр «{0}»"
ORGANIZATION_NOT_ALLOWED = "Організація {0} недоступна"
CASH_BOX_NOT_ALLOWED = "Каса {0} не належить організації {1}"
CURRENCY_NOT_ALLOWED = "Валюта {0} не є валютою каси {1}"
FIRST_SHEET_POSITIVE = "Перший номер аркуша має бути не менше 1"
INVALID_PART = "Невідомий вид частини звіту: {0}"

REQUIRED = {
    "organization": "Організація",
    "cash_box": "Каса",
    "currency": "Валюта",
    "date_from": "Період з",
    "date_to": "Період по",
    "first_sheet": "Перший номер аркуша",
    "part": "Вкладний аркуш / звіт касира",
}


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


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def cash_box_choices(organization):
    """Cash boxes of the organization (boxes marked for deletion are not offered)."""
    if not organization:
        return []
    return frappe.get_all(
        "Cash Box", filters={"organization": organization, "deletion_mark": 0}, pluck="name", order_by="name"
    )


def currency_choices(cash_box):
    """Currencies of the cash box: a box keeps its own single currency."""
    currency = frappe.db.get_value("Cash Box", cash_box, "currency") if cash_box else None
    return [currency] if currency else []


def main_cash_box(organization):
    if not organization:
        return None
    box = frappe.db.get_value("Organization", organization, "main_cash_box")
    if box and box in cash_box_choices(organization):
        return box
    return None


def last_printed_sheet(organization, cash_box, currency, year):
    """Number of the last printed sheet of the year; 0 when nothing is printed.

    The printing (GRO-352) records the printed sheets in `Cash Book Sheet Log` (organization, cash_box,
    currency, year, sheet); until that doctype exists nothing is considered printed.
    """
    if not frappe.db.exists("DocType", "Cash Book Sheet Log"):
        return 0
    rows = frappe.get_all(
        "Cash Book Sheet Log",
        filters={"organization": organization, "cash_box": cash_box, "currency": currency, "year": year},
        fields=["max(sheet) as last"],
    )
    return int(rows[0].last or 0) if rows else 0


def default_first_sheet(date_from, organization=None, cash_box=None, currency=None):
    """The sheet after the last printed one of the year of `date_from`; from 1 January — 1."""
    day = getdate(date_from)
    if (day.month, day.day) == (1, 1):
        return 1
    return last_printed_sheet(organization, cash_box, currency, day.year) + 1


def defaults(on_date=None):
    """Default parameter values (the current date when omitted)."""
    day = getdate(on_date or today())
    organization = _main_organization()
    cash_box = main_cash_box(organization)
    currency = currency_choices(cash_box)[0] if cash_box else None
    return {
        "organization": organization,
        "cash_box": cash_box,
        "currency": currency,
        "date_from": day,
        "date_to": day,
        "first_sheet": default_first_sheet(day, organization, cash_box, currency),
        "part": PART_BOTH,
    }


@frappe.whitelist()
def get_cash_box_choices(organization=None, txt=""):
    check_access()
    return [{"value": name, "description": ""} for name in cash_box_choices(organization) if txt.lower() in name.lower()]


def _normalize(filters):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, ""):
            filters[key] = value
    return filters


def validate_filters(filters):
    for key, label in REQUIRED.items():
        if filters.get(key) in (None, ""):
            frappe.throw(_(PARAMETER_REQUIRED).format(_(label)))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_(PERIOD_ORDER))
    if int(filters.first_sheet) < 1:
        frappe.throw(_(FIRST_SHEET_POSITIVE))
    if filters.part not in PARTS:
        frappe.throw(_(INVALID_PART).format(filters.part))
    allowed = _allowed_organizations()
    if allowed is not None and filters.organization not in allowed:
        frappe.throw(_(ORGANIZATION_NOT_ALLOWED).format(filters.organization))
    if filters.cash_box not in cash_box_choices(filters.organization):
        frappe.throw(_(CASH_BOX_NOT_ALLOWED).format(filters.cash_box, filters.organization))
    if filters.currency not in currency_choices(filters.cash_box):
        frappe.throw(_(CURRENCY_NOT_ALLOWED).format(filters.currency, filters.cash_box))


def execute(filters=None):
    check_access()
    filters = _normalize(filters)
    validate_filters(filters)
    return columns(filters), [], None


def columns(filters=None):
    # The calculation and the columns of the sheets are GRO-351.
    return [
        {"fieldname": "document", "label": _("Document Number"), "fieldtype": "Data", "width": 160},
    ]
