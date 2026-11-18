# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Bank Statement Line form (GRO-267, FND-004).

Source of truth: docs/гроші/рядок-банківської-виписки.md, "Поведінка полів › Шапка".
Value checks are GRO-268; list commands and colours are GRO-269.
"""

import frappe
from frappe import _

from hivefirm.core.forms import on_change, on_copy, on_create

DOCTYPE = "Bank Statement Line"
STATES = ("new", "matched", "posted", "skipped")
# the fields that only the bank exchange processing writes
PROTECTED_FIELDS = (
    "name",
    "bank_account",
    "operation_date",
    "amount",
    "currency",
    "counterparty_iban",
    "counterparty_code",
    "counterparty_name",
    "bank_document_number",
    "payment_purpose",
    "external_id",
    "document_type",
    "document",
    "error_message",
)
# editable until the document is created
POSTED_LOCKED_FIELDS = ("counterparty", "contract")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if hasattr(doc, "set"):
        doc.set(key, value)
    else:
        setattr(doc, key, value)


def read_only_fields(doc):
    """Fields that are read only in the form: the protected ones; counterparty and contract once a document is created."""
    fields = list(PROTECTED_FIELDS)
    if _get(doc, "line_state") == "posted":
        fields += POSTED_LOCKED_FIELDS
    return fields


def protected_field_label(fieldname):
    meta = frappe.get_meta(DOCTYPE)
    field = meta.get_field(fieldname)
    return _(field.label) if field else fieldname


def check_protected_fields(doc):
    """Server side of the read-only fields: a change outside the exchange processing is rejected."""
    if frappe.flags.get("bank_import") or doc.is_new():
        return
    before = doc.get_doc_before_save()
    if not before:
        return
    for fieldname in PROTECTED_FIELDS:
        if fieldname == "name":
            continue
        if _normalize(doc.get(fieldname)) != _normalize(before.get(fieldname)):
            frappe.throw(_("Поле „{0}“ рядка виписки змінювати не можна").format(protected_field_label(fieldname)))


def _normalize(value):
    if value in (None, ""):
        return None
    if isinstance(value, float):
        return round(value, 2)
    return value


def check_state_change(doc):
    """Manual state moves: skipped <-> new/matched; posted is set and removed by the system only."""
    if frappe.flags.get("bank_import") or doc.is_new():
        return
    before = doc.get_doc_before_save()
    if not before:
        return
    old, new = before.get("line_state"), doc.get("line_state")
    if old == new:
        if old == "posted":
            for fieldname in POSTED_LOCKED_FIELDS:
                if _normalize(doc.get(fieldname)) != _normalize(before.get(fieldname)):
                    frappe.throw(_("Рядок вже використано документом {0}").format(before.get("document")))
        return
    if old == "posted" and new == "skipped":
        frappe.throw(_("Рядок вже використано документом {0}").format(before.get("document")))
    if old == "posted" or new == "posted":
        frappe.throw(_("Стан „Створено документ“ встановлюється лише системою"))
    if "skipped" not in (old, new):
        # new <-> matched follows the counterparty, it is not set by hand
        _apply_counterparty_state(doc)


def _apply_counterparty_state(doc):
    state = _get(doc, "line_state")
    counterparty = _get(doc, "counterparty")
    if counterparty and state == "new":
        _set(doc, "line_state", "matched")
    elif not counterparty and state == "matched":
        _set(doc, "line_state", "new")


@on_create(DOCTYPE)
def on_create_line(doc):
    doc.line_state = "new"
    account = _get(doc, "bank_account")
    if account:
        currency = frappe.db.get_value("Bank Account", account, "currency")
        if currency:
            doc.currency = currency


@on_copy(DOCTYPE)
def on_copy_line(doc, source):
    frappe.throw(_("Копіювання рядка виписки заборонене"))


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    if _get(doc, "line_state") == "posted":
        return
    contract = _get(doc, "contract")
    if contract:
        owner = frappe.db.get_value("Counterparty Contract", contract, "counterparty")
        if owner != _get(doc, "counterparty"):
            _set(doc, "contract", None)
    _apply_counterparty_state(doc)


def _line(line):
    return frappe.get_doc(DOCTYPE, line) if isinstance(line, str) else line


def _write(line, values):
    """System writes bypass the read-only guards of validate."""
    frappe.db.set_value(DOCTYPE, line.name, values)
    line.update(values)


@frappe.whitelist()
def skip_line(line_name):
    """Command «Пропустити»: new/matched -> skipped; a line with a created document cannot be skipped."""
    line = frappe.get_doc(DOCTYPE, line_name)
    line.check_permission("write")
    if line.line_state == "posted":
        frappe.throw(_("Рядок вже використано документом {0}").format(line.document))
    _write(line, {"line_state": "skipped"})
    return line.line_state


@frappe.whitelist()
def return_line(line_name):
    """Command «Повернути»: skipped -> matched when the counterparty is set, else new."""
    line = frappe.get_doc(DOCTYPE, line_name)
    line.check_permission("write")
    if line.line_state == "posted":
        frappe.throw(_("Рядок вже використано документом {0}").format(line.document))
    if line.line_state != "skipped":
        return line.line_state
    _write(line, {"line_state": "matched" if line.counterparty else "new"})
    return line.line_state


def release_line(line_name):
    """A created document was cancelled or deleted: the line is matched again (called by the document tasks and GRO-289)."""
    line = frappe.get_doc(DOCTYPE, line_name)
    _write(line, {"document_type": None, "document": None, "line_state": "matched"})


def set_error(line, text):
    """Records why creating or posting the document failed (line: name or document)."""
    line = _line(line)
    _write(line, {"error_message": text})


def clear_error(line):
    """A successful creation clears the error."""
    line = _line(line)
    _write(line, {"error_message": None})
