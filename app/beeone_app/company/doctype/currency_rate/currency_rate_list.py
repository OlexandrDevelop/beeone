# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-050: Currency Rate list data, commands and the unloaded-rate warnings.

Source of truth: docs/компанія/курси-валют.md, "Форма запису" and "Дата завантаження".
"""

import frappe
from frappe import _
from frappe.utils import getdate, today

from beeone_app.company.doctype.currency_rate import currency_rate_form
from beeone_app.company.settings import ADMIN_ROLE

DOCTYPE = "Currency Rate"
LOAD_RATES_ROLES = (ADMIN_ROLE, "Бухгалтер")
COLUMNS = (
    ("rate_date", "Дата курсу"),
    ("currency", "Валюта"),
    ("rate", "Курс"),
    ("multiplicity", "Кратність"),
    ("source", "Джерело"),
    ("loaded_at", "Дата завантаження"),
)
SORT = "rate_date desc"
EDITABLE_IN_PLACE = ("rate", "multiplicity")
WARNING_UNLOADED = "Курс на {0} не завантажено"


def columns():
    """Columns of the list; the ones hidden by default are marked."""
    hidden = set(currency_rate_form.list_hidden_fields())
    return [{"fieldname": f, "label": _(label), "hidden": int(f in hidden)} for f, label in COLUMNS]


def visible_columns():
    return [c["fieldname"] for c in columns() if not c["hidden"]]


def read_only_fields(doc):
    """Fields not editable in place: the date and currency of a saved record, source, loaded_at."""
    return currency_rate_form.read_only_fields(doc)


def new_record_defaults(filters=None):
    """Defaults of a new record opened from a list filter (the currency card): filters.currency."""
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    currency = (filters or {}).get("currency")
    if isinstance(currency, (list, tuple)):
        currency = currency[1] if len(currency) == 2 and currency[0] == "=" else None
    return {"currency": currency} if currency else {}


def can_load_rates(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or bool(set(LOAD_RATES_ROLES) & set(frappe.get_roles(user)))


@frappe.whitelist()
def get_commands():
    """List commands with their availability for the current user."""
    return [
        {"label": "Скопіювати запис", "available": True},
        {"label": "Завантажити курси", "available": can_load_rates()},
    ]


@frappe.whitelist()
def copy_record(name):
    """The draft of «Скопіювати запис»: the on_copy rule of KOM-046 (date +1, source manual)."""
    from beeone_app.core import forms

    frappe.has_permission(DOCTYPE, "create", throw=True)
    source = frappe.get_doc(DOCTYPE, name)
    doc = frappe.new_doc(DOCTYPE)
    for fn in forms.registry.get_on_copy(DOCTYPE):
        fn(doc, source)
    return doc.as_dict()


def unloaded_warnings(on=None):
    """«Курс на {дата} не завантажено» for each nbu_download currency without an nbu record for today."""
    from beeone_app.company.currency_rates import last_loaded_date

    current = getdate(on or today())
    warnings = []
    for name in frappe.get_all("Currency", filters={"rate_method": "nbu_download"}, pluck="name", order_by="name asc"):
        loaded = last_loaded_date(name)
        if loaded is None or loaded < current:
            warnings.append(_(WARNING_UNLOADED).format(current.strftime("%d.%m.%Y")))
    return warnings


@frappe.whitelist()
def get_warnings():
    return unloaded_warnings()


@frappe.whitelist()
def get_list_settings():
    return {
        "columns": columns(),
        "order_by": SORT,
        "editable": list(EDITABLE_IN_PLACE),
        "commands": get_commands(),
        "warnings": unloaded_warnings(),
    }
