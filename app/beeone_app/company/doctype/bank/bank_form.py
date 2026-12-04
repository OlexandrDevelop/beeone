# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Bank form (KOM-038, FND-004, FND-005).

Source of truth: docs/компанія/банки.md, "Поведінка полів › Шапка".
Checks on save are KOM-039; the command "Створити контрагента банку" is KOM-041.
"""

import re

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Bank"
COPY_KEPT = ("title", "city", "address", "phone", "comment")
CLASSIFIER_READ_ONLY = ("mfo", "title", "edrpou", "city", "address", "phone", "is_active")
FOREIGN_CODE = re.compile(r"^F(\d+)$")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if hasattr(doc, "set"):
        doc.set(key, value)
    else:
        setattr(doc, key, value)


@frappe.whitelist()
def suggest_foreign_mfo():
    """Next service code F{n} of a foreign bank: one more than the largest F<number> in use (F1 first)."""
    top = 0
    for code in frappe.get_all(DOCTYPE, filters={"mfo": ["like", "F%"]}, pluck="mfo"):
        match = FOREIGN_CODE.match(code or "")
        if match:
            top = max(top, int(match.group(1)))
    return f"F{top + 1}"


@on_create(DOCTYPE)
def on_create_bank(doc):
    doc.is_active = 1
    doc.is_manual = 1
    doc.mfo = None


@on_copy(DOCTYPE)
def on_copy_bank(doc, source):
    for field in COPY_KEPT:
        _set(doc, field, _get(source, field))
    doc.mfo = None
    doc.edrpou = None
    doc.swift = None
    doc.is_active = 1
    doc.is_manual = 1
    doc.deletion_mark = 0


def _has_accounts(name):
    return bool(name) and bool(frappe.db.exists("Bank Account", {"bank": name}))


def read_only_fields(doc):
    fields = ["is_manual"]
    if not int(_get(doc, "is_manual", 1) or 0):
        fields += CLASSIFIER_READ_ONLY
    if "mfo" not in fields and _has_accounts(_get(doc, "name")):
        fields.append("mfo")
    return fields


@choice(DOCTYPE, "counterparty")
def counterparty_choice(doc, row=None):
    """Elements only, not marked for deletion, legal entities; with the bank's EDRPOU - the same code."""
    filters = {"is_group": 0, "deletion_mark": 0, "counterparty_kind": "legal_entity"}
    edrpou = (_get(doc, "edrpou") or "").strip()
    if edrpou:
        filters["edrpou"] = edrpou
    return filters


@on_change(DOCTYPE, "edrpou")
def on_change_edrpou(doc, row=None):
    digits = re.sub(r"\D", "", _get(doc, "edrpou") or "")
    if digits != (_get(doc, "edrpou") or ""):
        _set(doc, "edrpou", digits)
    if not digits or _get(doc, "counterparty"):
        return
    found = frappe.get_all(
        "Counterparty",
        filters={"edrpou": digits, "is_group": 0, "deletion_mark": 0, "counterparty_kind": "legal_entity"},
        pluck="name",
        limit=2,
    )
    if len(found) == 1:
        _set(doc, "counterparty", found[0])


@on_change(DOCTYPE, "swift")
def on_change_swift(doc, row=None):
    value = _get(doc, "swift")
    if value:
        _set(doc, "swift", value.strip().upper())


@on_change(DOCTYPE, "mfo")
def on_change_mfo(doc, row=None):
    """A Ukrainian MFO keeps digits only; a service code F<digits> is kept as it is."""
    value = (_get(doc, "mfo") or "").strip().upper()
    if not value.startswith("F"):
        value = re.sub(r"\D", "", value)
    _set(doc, "mfo", value)


def inactive_warning(bank):
    """Warning for an account form of an inactive bank (bank: document, dict or name), else None."""
    if isinstance(bank, str):
        bank = frappe.db.get_value(DOCTYPE, bank, ["title", "is_active"], as_dict=True)
    if not bank or int(_get(bank, "is_active", 1) or 0):
        return None
    return f"Банк „{_get(bank, 'title')}“ ліквідований або виключений з класифікатора"
