# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Choosing the numbering rule and composing the number string (KOM-167).

Source of truth: docs/компанія/нумерація.md, "Алгоритм присвоєння номера" (steps 1-3, 5).
Pure functions: the counter under lock and the autoname hook are KOM-168.
"""

import re

import frappe
from frappe.utils import cint, getdate, nowdate

DOCTYPE = "Numbering Setting"
DEFAULT_DIGITS = 8
DEFAULT_RESET = "yearly"
DEFAULT_SEPARATOR = "-"

# Registry of document abbreviations; unknown documents get the first letters of the name words.
ABBREVIATIONS = {
    "Customer Order": "ЗП",
}


def abbreviation(doctype):
    """Abbreviation of a document kind used as the prefix of its default rule."""
    if doctype in ABBREVIATIONS:
        return ABBREVIATIONS[doctype]
    return "".join(word[0] for word in (doctype or "").split() if word).upper()


def _get(obj, field, default=None):
    value = obj.get(field) if hasattr(obj, "get") else getattr(obj, field, None)
    return default if value is None else value


def _rule_name(doctype, scope_value):
    names = frappe.get_all(
        DOCTYPE,
        filters={"ref_doctype": doctype, "scope": scope_value or ""},
        pluck="name",
        limit=1,
        ignore_permissions=True,
    )
    if not names and not scope_value:
        # an unscoped rule may be stored with NULL scope
        names = frappe.get_all(
            DOCTYPE,
            filters={"ref_doctype": doctype, "scope": ["is", "not set"]},
            pluck="name",
            limit=1,
            ignore_permissions=True,
        )
    return names[0] if names else None


def find_rule(doctype, scope_value=None):
    """The rule of a document: with the scope, else without scope, else the created default rule."""
    if scope_value:
        name = _rule_name(doctype, scope_value)
        if name:
            return frappe.get_doc(DOCTYPE, name)
    name = _rule_name(doctype, "")
    if name:
        return frappe.get_doc(DOCTYPE, name)
    return _create_default_rule(doctype)


def _create_default_rule(doctype):
    rule = frappe.get_doc(
        {
            "doctype": DOCTYPE,
            "ref_doctype": doctype,
            "scope": "",
            "prefix": abbreviation(doctype),
            "digits": DEFAULT_DIGITS,
            "reset": DEFAULT_RESET,
            "separator": DEFAULT_SEPARATOR,
            "scope_chars": 0,
        }
    )
    rule.insert(ignore_permissions=True)
    return rule


def number_date(rule, doc):
    """The date of the number: the rule's date field of the document; empty -> today."""
    date_field = _get(rule, "date_field")
    value = _get(doc, date_field) if date_field and doc is not None else None
    return getdate(value or nowdate())


def period_part(rule, date):
    """Reset period part: nothing, YY or YYMM."""
    reset = _get(rule, "reset", DEFAULT_RESET)
    if reset == "yearly":
        return getdate(date).strftime("%y")
    if reset == "monthly":
        return getdate(date).strftime("%y%m")
    return ""


def _scope_part(rule, doc):
    chars = cint(_get(rule, "scope_chars"))
    if chars <= 0:
        return ""
    value = _get(rule, "scope")
    if not value:
        scope_field = _get(rule, "scope_field")
        value = _get(doc, scope_field) if scope_field and doc is not None else ""
    return str(value or "")[:chars]


def _join(rule, doc, date, counter):
    separator = _get(rule, "separator", DEFAULT_SEPARATOR)
    digits = cint(_get(rule, "digits")) or DEFAULT_DIGITS
    number = str(cint(counter)).zfill(digits)
    parts = [_get(rule, "prefix", ""), _scope_part(rule, doc), period_part(rule, date), number]
    return separator.join(part for part in parts if part)


def compose(rule, doc, counter):
    """prefix + sep + [scope chars + sep] + [period + sep] + counter padded with zeros to `digits`."""
    return _join(rule, doc, number_date(rule, doc), counter)


def example_number(rule):
    """Example of a number for the form: counter 1 and today's date."""
    return _join(rule, None, getdate(nowdate()), 1)


def clean_number(name):
    """Plain serial number for printing: the last number of the name without leading zeros."""
    found = re.findall(r"\d+", name or "")
    return (found[-1].lstrip("0") or "0") if found else ""
