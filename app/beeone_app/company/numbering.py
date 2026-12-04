# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Choosing the numbering rule and composing the number string (KOM-167).

Source of truth: docs/компанія/нумерація.md, "Алгоритм присвоєння номера".
KOM-167: choosing the rule and composing the number (pure functions).
KOM-168: the counter under lock, `next_number`, `reserve`, manual change of a number, deletion guard.
"""

import hashlib
import re

import frappe
from frappe.utils import cint, cstr, getdate, now, nowdate

DOCTYPE = "Numbering Setting"
COUNTER = "Numbering Counter"
# Roles with the right "Змінювати номери документів" (docs/компанія/нумерація.md, open questions).
NUMBER_EDITOR_ROLES = ("Адміністратор", "Бухгалтер", "System Manager")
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


# ---------------------------------------------------------------- counter under lock (KOM-168)


def _scope_value(doctype, doc):
    """Value of the scope field of the document for which a scoped rule of the kind exists."""
    if doc is None:
        return None
    fields = frappe.get_all(
        DOCTYPE,
        filters={"ref_doctype": doctype, "scope": ["!=", ""]},
        pluck="scope_field",
        distinct=True,
        ignore_permissions=True,
    )
    for scope_field in fields:
        value = _get(doc, scope_field) if scope_field else None
        if value and _rule_name(doctype, value):
            return value
    return None


def _setting_key(rule):
    key = _get(rule, "setting_key")
    if key:
        return key
    key = f"{_get(rule, 'ref_doctype')}:{_get(rule, 'scope', '')}"
    return hashlib.sha1(key.encode()).hexdigest() if len(key) > 140 else key


def _counter_name(setting_key, period):
    name = f"{setting_key}|{period}"
    return hashlib.sha1(name.encode()).hexdigest() if len(name) > 140 else name


def _lock_counter(setting_key, period):
    """The counter row of (rule, period), created when missing, locked until the end of the transaction."""
    from frappe.beeone import db

    name = _counter_name(setting_key, period)
    stamp = now()
    db.insert_missing(
        COUNTER,
        {
            "name": name,
            "creation": stamp,
            "modified": stamp,
            "modified_by": frappe.session.user,
            "owner": frappe.session.user,
            "docstatus": 0,
            "idx": 0,
            "setting_key": setting_key,
            "period": period,
            "value": 0,
        },
    )
    row = db.lock_row(COUNTER, name, ["value"], change_field="value")
    return name, cint(row.value if row else 0)


def next_number(doctype, doc=None):
    """The next number of the document by its rule: the counter of (rule, period) is taken under FOR UPDATE.

    The counter never goes down, so a number of a deleted document is not used again.
    """
    rule = find_rule(doctype, _scope_value(doctype, doc))
    period = period_part(rule, number_date(rule, doc))
    return _take(rule, doc, period, 1)[1]


def _take(rule, doc, period, count):
    key = _setting_key(rule)
    name, current = _lock_counter(key, period)
    frappe.db.set_value(COUNTER, name, "value", current + count, update_modified=False)
    return current + 1, compose(rule, doc, current + 1)


def autoname(doc, method=None):
    """Autoname hook of documents numbered by rules: `doc.name` = the next number."""
    doc.name = next_number(doc.doctype, doc)


def reserve(doctype, scope_value, n, date=None):
    """Reserve `n` numbers ahead for a bulk load; returns range(first, last + 1) of the counter values.

    The next automatic number goes on after the block. `date` picks the period (default: today).
    """
    n = cint(n)
    if n < 1:
        frappe.throw("Кількість номерів має бути більшою за нуль")
    rule = find_rule(doctype, scope_value or None)
    period = period_part(rule, date or nowdate())
    first = _take(rule, None, period, n)[0]
    return range(first, first + n)


# ---------------------------------------------------------------- manual change of a number (KOM-168)


def can_edit_number(user=None):
    """The user has the right «Змінювати номери документів»."""
    user = user or frappe.session.user
    if user == "Administrator":
        return True
    return bool(set(frappe.get_roles(user)) & set(NUMBER_EDITOR_ROLES))


def change_number(doctype, name, new_name):
    """Change the number of a document by hand before posting; the counter of the rule is not lowered."""
    if not can_edit_number():
        frappe.throw("Недостатньо прав для зміни номера документа", frappe.PermissionError)
    new_name = cstr(new_name).strip()
    if not new_name:
        frappe.throw("Вкажіть номер документа")
    if new_name == name:
        return name
    if cint(frappe.db.get_value(doctype, name, "docstatus")):
        frappe.throw("Номер проведеного документа змінювати не можна")
    if frappe.db.exists(doctype, new_name):
        frappe.throw(f"Документ з номером „{new_name}“ уже існує")
    return frappe.rename_doc(doctype, name, new_name, force=True, validate=False)


def check_rule_deletable(doc, method=None):
    """on_trash of a rule: a rule that has a counter (numbers were assigned) is changed, not deleted."""
    key = _setting_key(doc)
    if frappe.db.exists(COUNTER, {"setting_key": key}):
        frappe.throw("Правило використовується; змініть його, а не видаляйте")


# ---------------------------------------------------------------- list and form commands (KOM-169)

ADMIN_ROLE = "Адміністратор"


@frappe.whitelist()
def example_for(values):
    """«Приклад номера» of the form: the example by the current (unsaved) values of the rule."""
    return example_number(frappe.parse_json(values) or {})


@frappe.whitelist()
def create_rules_for_organizations(ref_doctype):
    """Create a rule with the scope of the organization for every organization that has a document prefix.

    Skips organizations marked for deletion, without a prefix, or that already have a rule of the kind.
    Returns the number of created rules.
    """
    if not ({ADMIN_ROLE, "System Manager"} & set(frappe.get_roles())) and frappe.session.user != "Administrator":
        frappe.throw("Недостатньо прав для створення правил нумерації", frappe.PermissionError)
    if not ref_doctype:
        frappe.throw("Вкажіть вид документа")
    organizations = frappe.get_all(
        "Organization",
        filters={"deletion_mark": 0, "document_prefix": ["not in", ["", None]]},
        fields=["name", "document_prefix"],
        order_by="name",
        ignore_permissions=True,
    )
    created = 0
    for org in organizations:
        if _rule_name(ref_doctype, org.name):
            continue
        frappe.get_doc(
            {
                "doctype": DOCTYPE,
                "ref_doctype": ref_doctype,
                "scope": org.name,
                "scope_field": "organization",
                "prefix": org.document_prefix,
                "digits": DEFAULT_DIGITS,
                "reset": DEFAULT_RESET,
                "separator": DEFAULT_SEPARATOR,
                "scope_chars": 0,
            }
        ).insert(ignore_permissions=True)
        created += 1
    return created
