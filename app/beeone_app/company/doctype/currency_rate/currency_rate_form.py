# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Currency Rate record form (KOM-046, FND-004, FND-005).

Source of truth: docs/компанія/курси-валют.md, "Форма запису".
Server checks on save are KOM-047; the slice of the last rates is KOM-048;
the calculation from another currency is KOM-049.
"""

import frappe
from frappe.utils import add_days, cint, flt, getdate, today

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Currency Rate"
FRIDAY = 4
MAX_RATE = 9999999.9999
DEFAULT_MIN_DATE = "2000-01-01"
DEFAULT_DAYS_AHEAD = 1
WARNING_CALCULATED = "Курс розраховується автоматично від „{0}“; ручна зміна буде перезаписана при наступному розрахунку"
WARNING_EXISTS = "На {0} для валюти „{1}“ курс уже встановлено"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _is_saved(doc):
    name = _get(doc, "name")
    return bool(name) and bool(frappe.db.exists(DOCTYPE, name))


def _previous(doc, fieldname):
    before = getattr(doc, "get_doc_before_save", lambda: None)()
    return _get(before, fieldname) if before else None


def _setting(name, default):
    from beeone_app.company.settings import get_setting

    value = get_setting(name)
    return default if value in (None, "") else value


def _last_record(currency, before=None):
    """The latest record of the currency (the KOM-048 slice, taken directly until it is available)."""
    if not currency:
        return None
    filters = {"currency": currency}
    if before:
        filters["rate_date"] = ["<=", before]
    rows = frappe.get_all(
        DOCTYPE, filters=filters, fields=["rate", "multiplicity", "rate_date"],
        order_by="rate_date desc", limit=1,
    )
    return rows[0] if rows else None


def _last_multiplicity(currency):
    record = _last_record(currency)
    return cint(record["multiplicity"]) if record and cint(record["multiplicity"]) >= 1 else 1


def min_date():
    return getdate(_setting("rate_min_date", DEFAULT_MIN_DATE))


def max_date(on=None):
    """Next working day: today + rate_max_days_ahead; on Friday the Monday (+3 for the default 1)."""
    current = getdate(on or today())
    days = cint(_setting("rate_max_days_ahead", DEFAULT_DAYS_AHEAD))
    if current.weekday() == FRIDAY:
        days += 2
    return add_days(current, days)


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def _exists_warning(doc):
    currency, rate_date = _get(doc, "currency"), _get(doc, "rate_date")
    if not (currency and rate_date):
        return
    filters = {"currency": currency, "rate_date": getdate(rate_date)}
    name = _get(doc, "name")
    if name:
        filters["name"] = ["!=", name]
    if frappe.db.exists(DOCTYPE, filters):
        frappe.msgprint(frappe._(WARNING_EXISTS).format(getdate(rate_date).strftime("%d.%m.%Y"), currency), indicator="orange")


@on_create(DOCTYPE)
def on_create_currency_rate(doc):
    doc.rate_date = getdate(today())
    doc.source = "manual"
    doc.rate = None
    doc.loaded_at = None
    currency = _context(doc).get("currency") or _get(doc, "currency")
    if currency:
        doc.currency = currency
        doc.multiplicity = _last_multiplicity(currency)
    else:
        doc.multiplicity = 1


@on_copy(DOCTYPE)
def on_copy_currency_rate(doc, source):
    rate_date = _get(source, "rate_date")
    doc.rate_date = add_days(getdate(rate_date), 1) if rate_date else getdate(today())
    for field in ("currency", "rate", "multiplicity"):
        doc.set(field, _get(source, field))
    doc.source = "manual"
    doc.loaded_at = None


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    currency = _get(doc, "currency")
    if not currency:
        return
    # the rate is not suggested, only the multiplicity
    doc.multiplicity = _last_multiplicity(currency)
    _exists_warning(doc)
    if frappe.db.get_value("Currency", currency, "rate_method") == "calculated":
        base = frappe.db.get_value("Currency", currency, "rate_base_currency") or _accounting_currency()
        frappe.msgprint(frappe._(WARNING_CALCULATED).format(base), indicator="orange")


@on_change(DOCTYPE, "rate_date")
def on_change_rate_date(doc, row=None):
    rate_date = _get(doc, "rate_date")
    if not rate_date:
        return
    value = getdate(rate_date)
    if value < min_date() or value > max_date():
        # out of range: the previous date stays (the default for a new record)
        previous = _previous(doc, "rate_date")
        doc.rate_date = getdate(previous) if previous else getdate(today())
        return
    # rate and multiplicity are not touched
    _exists_warning(doc)


def _manual_edit(doc):
    """Manual editing of a record loaded from NBU makes it a manual one; loaded_at is kept."""
    if _get(doc, "source") == "nbu":
        doc.source = "manual"


@on_change(DOCTYPE, "rate")
def on_change_rate(doc, row=None):
    value = _get(doc, "rate")
    if value is not None and flt(value) <= 0:
        doc.rate = _previous(doc, "rate")
        return
    if value is not None and flt(value) > MAX_RATE:
        doc.rate = MAX_RATE
        return
    _manual_edit(doc)


@on_change(DOCTYPE, "multiplicity")
def on_change_multiplicity(doc, row=None):
    value = _get(doc, "multiplicity")
    if value is not None and (flt(value) != cint(value) or cint(value) < 1):
        previous = _previous(doc, "multiplicity")
        doc.multiplicity = cint(previous) if previous else 1
        return
    _manual_edit(doc)


@choice(DOCTYPE, "currency")
def currency_choice(doc, row=None):
    """Not the accounting currency, not marked for deletion, only manual / nbu_download methods."""
    filters = {"deletion_mark": 0, "rate_method": ["in", ["manual", "nbu_download"]]}
    accounting = _accounting_currency()
    if accounting:
        filters["name"] = ["!=", accounting]
    return filters


def read_only_fields(doc):
    fields = ["source", "loaded_at"]
    if _is_saved(doc):
        fields += ["rate_date", "currency"]
    return fields


def field_limits(doc=None, fieldname=None):
    limits = {
        "rate_date": {"min_date": str(min_date()), "max_date": str(max_date())},
        "rate": {"min": 0, "exclusive_min": 1, "max": MAX_RATE},
        "multiplicity": {"min": 1, "integer": 1},
    }
    return limits.get(fieldname, {}) if fieldname else limits


def list_hidden_fields():
    """Hidden in the list by default."""
    return ["loaded_at"]
