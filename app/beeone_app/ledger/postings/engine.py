# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""A1 «Формування проводок документа» (docs/бухоблік/проводки-документів.md)."""

import frappe
from frappe.beeone.registers import posting
from frappe.beeone.registers.record_set import RecordSet, register_write

from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.entry_writer import write_entries
from beeone_app.ledger.policy import ledger_check_date, ledger_enabled_on
from beeone_app.ledger.postings import PostingContext, rules_for

# keys of a rule result -> keys of write_entries
_KEYS = {
    "dr": "account_dr",
    "cr": "account_cr",
    "dr_subconto": "subconto_dr",
    "cr_subconto": "subconto_cr",
}


def _operation(doc):
    return doc.get("operation") or doc.get("operation_type") or doc.get("operation_kind") or doc.get("kind")


def _source_rows(doc, source: str) -> list:
    if source == "header":
        return [None]
    kind, _sep, name = source.partition(":")
    if kind == "table":
        return list(doc.get(name) or [])
    return RecordSet(name, doc.doctype, doc.name).read()


def _entry(rule, raw: dict) -> dict:
    entry = {_KEYS.get(key, key): value for key, value in raw.items()}
    entry["rule_code"] = rule.code
    return entry


def ledger_entries(doc) -> list[dict]:
    """A1: the entries of the document, ready for ``write_entries``; empty when the organization keeps no ledger."""
    moment = posting.document_moment(doc)
    if not ledger_enabled_on(doc.organization, ledger_check_date(doc, moment.date)):
        return []
    # «Відображати в бухобліку» (як ОтражатьВБухгалтерскомУчете в 1С): вимкнена позначка — документ без проводок
    if doc.meta.has_field("reflect_in_ledger") and not doc.get("reflect_in_ledger"):
        return []
    from beeone_app.ledger.postings import batches

    flags = getattr(doc, "flags", None)
    if flags is not None:
        # the batch queues of the document are read again: the documents before it may have changed since
        for key in ("ledger_batch_layers", "ledger_batch_rows", "ledger_batch_costs", "ledger_allocations"):
            flags.pop(key, None)
    entries = []
    for rule in rules_for(doc.doctype, _operation(doc)):
        for row in _source_rows(doc, rule.source):
            ctx = PostingContext(doc, row, rule.source)
            if rule.when and not rule.when(ctx):
                continue
            entries.extend(_entry(rule, raw) for raw in (rule.func(ctx) or []))
    # the subconto «Партії» of the stock accounts, for every document at once
    return batches.assign(doc, entries)


def _ensure_movements(doctype: str) -> None:
    """Show the register in «Рухи документа» and let the cancellation delete its rows."""
    from frappe.beeone.registers import meta

    registers = meta.movement_registers(doctype)
    if LEDGER_ENTRY in registers:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(doctype, [*registers, LEDGER_ENTRY])


def ensure_movement_registers() -> None:
    """On migrate: every document with posting rules declares «Бухгалтерський» (Ledger Entry) among its registers, so a
    fresh site shows it in «Рухи документа» before the first posting (a document whose only movements are entries — the
    provisions, the vacation reserve, the return from lease — would otherwise look like one without movements)."""
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", LEDGER_ENTRY):
        return
    from beeone_app.ledger import postings

    for doctype in sorted({r.doctype for r in postings._RULES}):
        if frappe.db.exists("DocType", doctype) and frappe.get_meta(doctype).is_submittable:
            _ensure_movements(doctype)


def extend_movements(doc, unpost: bool = False) -> None:
    """Movement extender: write the entries of the document in the transaction of its posting, or delete them."""
    if not _has_any_rules(doc.doctype):
        return
    if unpost:
        with register_write():
            RecordSet(LEDGER_ENTRY, doc.doctype, doc.name).delete()
        return
    _ensure_movements(doc.doctype)
    write_entries(doc, ledger_entries(doc))


def _has_any_rules(doctype: str) -> bool:
    from beeone_app.ledger import postings

    return any(r.doctype == doctype for r in postings._RULES)
