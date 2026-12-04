# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Currency form (KOM-031, FND-004/005).

Source of truth: docs/компанія/валюти.md, "Поведінка полів › Шапка".
Server checks on save are KOM-032…034.
"""

import frappe

from beeone_app.company.doctype.currency.currency_checks import ACCOUNTING_CODE
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Currency"
MANUAL = "manual"
NBU = "nbu_download"
CALCULATED = "calculated"
MARKUP_MIN = -100  # exclusive
MARKUP_MAX = 1000
DIGITS_MIN = 0
DIGITS_MAX = 4
HEADER_FIELDS = (
    "currency_name", "numeric_code", "title", "symbol", "rate_method", "rate_base_currency",
    "rate_markup", "fraction_digits", "words_main_forms", "words_main_gender",
    "words_fraction_forms", "words_fraction_gender", "comment", "deletion_mark",
)
COPY_CLEARED = ("currency_name", "numeric_code")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _flags(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return flags if flags is not None else {}


def _code(doc):
    return (_get(doc, "currency_name") or _get(doc, "name") or "").strip().upper()


def is_accounting(doc):
    return _code(doc) == ACCOUNTING_CODE


def _is_saved(doc):
    name = _get(doc, "name")
    return bool(name) and bool(frappe.db.exists(DOCTYPE, name))


@on_create(DOCTYPE)
def on_create_currency(doc):
    doc.rate_method = MANUAL
    doc.rate_markup = 0
    doc.fraction_digits = 2
    doc.deletion_mark = 0


@on_copy(DOCTYPE)
def on_copy_currency(doc, source):
    for field in COPY_CLEARED:
        doc.set(field, None)
    doc.deletion_mark = 0


@on_change(DOCTYPE, "currency_name")
def on_change_code(doc, row=None):
    doc.currency_name = (_get(doc, "currency_name") or "").strip().upper()


@on_change(DOCTYPE, "rate_method")
def on_change_rate_method(doc, row=None):
    method = _get(doc, "rate_method")
    if is_accounting(doc):
        # UAH: rate 1 / 1, the method is not applicable
        doc.rate_method = MANUAL
        method = MANUAL
    if method in (MANUAL, NBU):
        doc.rate_base_currency = None
        doc.rate_markup = 0


@on_change(DOCTYPE, "rate_markup")
def on_change_rate_markup(doc, row=None):
    flags = _flags(doc)
    value = _get(doc, "rate_markup", 0)
    if value <= MARKUP_MIN:
        # rejected: the previous accepted value stays
        doc.rate_markup = flags.get("rate_markup_accepted", 0)
        return
    value = min(value, MARKUP_MAX)
    doc.rate_markup = value
    flags["rate_markup_accepted"] = value


@on_change(DOCTYPE, "fraction_digits")
def on_change_fraction_digits(doc, row=None):
    doc.fraction_digits = max(DIGITS_MIN, min(DIGITS_MAX, int(_get(doc, "fraction_digits", 2))))


@choice(DOCTYPE, "rate_base_currency", message="Валюту „{значення}“ не можна обрати основною для розрахунку курсу")
def rate_base_currency_choice(doc, row=None):
    """Manual or NBU rate method only (no chains), not itself, not UAH, not marked for deletion."""
    excluded = {ACCOUNTING_CODE}
    for name in (_get(doc, "name"), _get(doc, "currency_name")):
        if name:
            excluded.add(name)
    return {
        "rate_method": ["in", [MANUAL, NBU]],
        "name": ["not in", sorted(excluded)],
        "deletion_mark": 0,
    }


def is_used(doc):
    if not _is_saved(doc):
        return False
    from beeone_app.company.doctype.currency.currency_checks import is_used as _used

    return _used(_get(doc, "name"))


def read_only_fields(doc):
    if is_accounting(doc):
        return ["currency_name", "numeric_code", "rate_method", "fraction_digits"]
    if is_used(doc):
        return ["currency_name", "numeric_code"]
    return []


def visible_fields(doc):
    from beeone_app.company.settings import is_enabled

    shown = set(HEADER_FIELDS)
    if _get(doc, "rate_method", MANUAL) != CALCULATED:
        shown -= {"rate_base_currency", "rate_markup"}
    if is_accounting(doc) or not is_enabled("use_multi_currency"):
        shown.discard("rate_method")
    return shown
