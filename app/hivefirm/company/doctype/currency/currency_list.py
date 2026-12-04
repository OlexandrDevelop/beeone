# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-035: Currency list data and picker filters (docs/компанія/валюти.md, «Форми»)."""

import frappe
from frappe import _

from hivefirm.company.settings import ADMIN_ROLE

DOCTYPE = "Currency"
REGISTER = "Currency Rate"
LOAD_RATES_ROLES = (ADMIN_ROLE, "Бухгалтер")
COLUMNS = (
    ("currency_name", "Код"),
    ("title", "Найменування"),
    ("symbol", "Символ"),
    ("rate_method", "Спосіб встановлення курсу"),
    ("last_rate", "Останній курс"),
    ("last_rate_date", "Дата останнього курсу"),
)
CHOICE_COLUMNS = (("currency_name", "Код"), ("title", "Найменування"))
COMMANDS = ("Завантажити курси", "Курси валюти", "Підібрати з класифікатора")


def _accounting_currency():
    return frappe.db.get_single_value("HiveFirm Settings", "accounting_currency")


def _last_rates():
    from frappe.beeone.registers import slice_last

    return {row["currency"]: row for row in slice_last(REGISTER)}


def columns():
    return [{"fieldname": f, "label": _(label)} for f, label in COLUMNS]


@frappe.whitelist()
def get_list_data():
    """Rows of the list: the last slice of Currency Rate per currency, sorted by code."""
    accounting = _accounting_currency()
    rates = _last_rates()
    rows = []
    for cur in frappe.get_all(
        DOCTYPE,
        fields=["name", "currency_name", "title", "symbol", "rate_method", "deletion_mark"],
    ):
        code = cur.currency_name or cur.name
        if code == "UAH":
            rate, date = 1, None
        else:
            row = rates.get(cur.name) or {}
            rate, date = row.get("rate"), row.get("rate_date") or row.get("period")
        rows.append(
            {
                "name": cur.name,
                "currency_name": code,
                "title": cur.title,
                "symbol": cur.symbol,
                "rate_method": cur.rate_method,
                "last_rate": rate,
                "last_rate_date": date,
                "deletion_mark": int(cur.deletion_mark or 0),
                "bold": code == accounting or cur.name == accounting,
            }
        )
    rows.sort(key=lambda r: r["currency_name"] or "")
    return {"columns": columns(), "data": rows}


def can_load_rates(user=None):
    """«Завантажити курси»: Administrator and Бухгалтер only."""
    user = user or frappe.session.user
    return user == "Administrator" or bool(set(LOAD_RATES_ROLES) & set(frappe.get_roles(user)))


@frappe.whitelist()
def get_commands():
    """List commands with their availability for the current user."""
    return [
        {"label": "Завантажити курси", "available": can_load_rates()},
        {"label": "Курси валюти", "available": True},
        {"label": "Підібрати з класифікатора", "available": True},
    ]


def rates_filter(currency):
    """Filter of the Currency Rate list for «Курси валюти» and the form section."""
    return {"currency": currency}


def get_link_filters():
    """Picker filters: not marked for deletion; only the accounting currency when multi-currency is off."""
    filters = {"deletion_mark": 0}
    if not frappe.db.get_single_value("HiveFirm Settings", "use_multi_currency"):
        filters["name"] = _accounting_currency() or ""
    return filters


@frappe.whitelist()
def get_choice_data():
    return {
        "columns": [{"fieldname": f, "label": _(label)} for f, label in CHOICE_COLUMNS],
        "search_fields": ["currency_name", "title", "numeric_code"],
        "filters": get_link_filters(),
        "accounting": _accounting_currency(),
    }
