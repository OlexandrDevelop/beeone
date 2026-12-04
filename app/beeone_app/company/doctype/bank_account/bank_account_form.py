# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Bank Account form (KOM-090, FND-004).

Source of truth: docs/компанія/банківські-рахунки.md, "Поведінка полів › Шапка".
Checks on save are KOM-091; closing is KOM-092; the lock of a used account is KOM-093.
"""

import re

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Bank Account"
OWNER_DOCTYPES = {"organization": "Organization", "counterparty": "Counterparty"}
CONFIRM_MAIN = "Рахунок вказано основним. Зняти ознаку основного?"
CONFIRM_OWNER = "Власника буде очищено. Продовжити?"
WARNING_MFO = "Код банку в IBAN (МФО {0}) не збігається з МФО банку „{1}“ ({2})"
COPY_KEPT = ("owner_type", "owner", "bank", "currency", "payment_purpose_default", "payment_limit", "comment")
SPACES = re.compile(r"[\s   ]+")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if hasattr(doc, "set"):
        doc.set(key, value)
    else:
        setattr(doc, key, value)


def _flags(doc):
    return doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)


def accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def main_organization():
    """The main organization of the user (User Default), else the only organization not marked for deletion."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    found = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2)
    return found[0] if len(found) == 1 else None


def set_owner_doctype(doc):
    _set(doc, "owner_doctype", OWNER_DOCTYPES.get(_get(doc, "owner_type")))


def auto_title(iban, bank):
    """"{iban}, {bank title}"; empty when the IBAN or the bank is empty."""
    if not iban or not bank:
        return ""
    title = frappe.db.get_value("Bank", bank, "title") or bank
    return f"{iban}, {title}"


def _is_ua(iban):
    return bool(iban) and iban.startswith("UA") and len(iban) == 29


def _recalculate_title(doc, previous_iban=None, previous_bank=None):
    """Recalculate the automatic title unless it was changed by hand."""
    title = (_get(doc, "title") or "").strip()
    flags = _flags(doc)
    last = flags.get("title_autofill") if flags is not None else None
    frozen = bool(title) and title != last and title != auto_title(previous_iban, previous_bank)
    if frozen:
        return
    value = auto_title(_get(doc, "iban"), _get(doc, "bank"))
    _set(doc, "title", value)
    if flags is not None:
        flags.title_autofill = value


def _saved_values(doc):
    name = _get(doc, "name")
    if name and not _get(doc, "__islocal") and frappe.db.exists(DOCTYPE, name):
        return frappe.db.get_value(DOCTYPE, name, ["iban", "bank"]) or (None, None)
    return (None, None)


@on_create(DOCTYPE)
def on_create_bank_account(doc):
    if not _get(doc, "owner_type"):
        doc.owner_type = "organization"
    if doc.owner_type == "organization" and not _get(doc, "owner"):
        doc.owner = main_organization()
    set_owner_doctype(doc)
    doc.currency = accounting_currency()
    doc.payment_limit = 0
    doc.is_closed = 0
    doc.deletion_mark = 0


@on_copy(DOCTYPE)
def on_copy_bank_account(doc, source):
    for field in COPY_KEPT:
        _set(doc, field, _get(source, field))
    for field in ("code", "iban", "title", "closing_date"):
        _set(doc, field, None)
    set_owner_doctype(doc)
    doc.is_closed = 0
    doc.deletion_mark = 0


@on_change(DOCTYPE, "owner_type")
def on_change_owner_type(doc, row=None):
    if _get(doc, "owner"):
        confirm(CONFIRM_OWNER)
    doc.owner = None
    if _get(doc, "owner_type") == "organization":
        doc.currency = accounting_currency()
        doc.owner = main_organization()
    set_owner_doctype(doc)


def main_owner_doctypes(doc):
    """(doctype, name) of the owner when this account is its main bank account, else None."""
    owner_doctype = OWNER_DOCTYPES.get(_get(doc, "owner_type"))
    name, owner = _get(doc, "name"), _get(doc, "owner")
    if not (owner_doctype and name and owner and frappe.get_meta(owner_doctype).has_field("main_bank_account")):
        return None
    if frappe.db.get_value(owner_doctype, owner, "main_bank_account") == name:
        return owner_doctype, owner
    return None


@on_change(DOCTYPE, "is_closed")
def on_change_is_closed(doc, row=None):
    if not int(_get(doc, "is_closed", 0) or 0):
        _set(doc, "closing_date", None)
        return
    if main_owner_doctypes(doc):
        confirm(CONFIRM_MAIN)
    if not _get(doc, "closing_date"):
        _set(doc, "closing_date", frappe.utils.nowdate())


@on_change(DOCTYPE, "owner")
def on_change_owner(doc, row=None):
    """bank, iban, currency and title do not depend on the owner."""


@on_change(DOCTYPE, "iban")
def on_change_iban(doc, row=None):
    previous_iban, previous_bank = _saved_values(doc)
    raw = _get(doc, "iban") or ""
    iban = SPACES.sub("", raw).upper()
    if iban != raw:
        _set(doc, "iban", iban)
    if _is_ua(iban) and not _get(doc, "bank"):
        bank = frappe.db.get_value("Bank", {"mfo": iban[4:10], "deletion_mark": 0}, "name")
        if bank:
            _set(doc, "bank", bank)
    _recalculate_title(doc, previous_iban, _get(doc, "bank") if previous_bank is None else previous_bank)


@on_change(DOCTYPE, "bank")
def on_change_bank(doc, row=None):
    previous_iban, previous_bank = _saved_values(doc)
    _recalculate_title(doc, _get(doc, "iban") if previous_iban is None else previous_iban, previous_bank)
    iban, bank = _get(doc, "iban"), _get(doc, "bank")
    if not (bank and _is_ua(iban)):
        return
    title, mfo = frappe.db.get_value("Bank", bank, ["title", "mfo"]) or (bank, None)
    if mfo and mfo != iban[4:10]:
        frappe.msgprint(frappe._(WARNING_MFO).format(iban[4:10], title, mfo), indicator="orange")


def _saved_link(doc, fieldname):
    name = _get(doc, "name")
    if name and not _get(doc, "__islocal") and frappe.db.exists(DOCTYPE, name):
        return frappe.db.get_value(DOCTYPE, name, fieldname)
    return None


@choice(DOCTYPE, "bank")
def choice_bank(doc, row=None):
    """Only active banks; an already saved account keeps its bank even when it was closed later."""
    if _get(doc, "bank") and _saved_link(doc, "bank") == _get(doc, "bank"):
        return {}
    return {"is_active": 1, "deletion_mark": 0}


@choice(DOCTYPE, "owner")
def choice_owner(doc, row=None):
    if _get(doc, "owner_type") == "counterparty":
        return {"is_group": 0, "deletion_mark": 0}
    return {"deletion_mark": 0}
