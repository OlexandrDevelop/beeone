# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Organization form (KOM-060, FND-004).

Source of truth: docs/компанія/організації.md, "Поведінка полів › Шапка".
"""

import frappe

from beeone_app.core import forms
from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Organization"
LE = "legal_entity"
FOP = "individual_entrepreneur"
CONFIRM_KIND = "Поля, що не стосуються вибраного виду особи, буде очищено. Продовжити?"
FOP_FIELDS = ("rnokpp", "proprietor_name", "passport_series_number")
COPY_CLEARED = ("code", "edrpou", "rnokpp", "proprietor_name", "vat_number", "document_prefix",
                "logo", "stamp_image", "signature_image", "passport_series_number", "own_counterparty")


def _fop_name(doc):
    proprietor = (doc.get("proprietor_name") or "").strip()
    return f"ФОП {proprietor}" if proprietor else None


def _is_autofilled(doc):
    """full_name is empty or was produced by the autofill (the handlers get no previous value)."""
    full_name = (doc.get("full_name") or "").strip()
    last = doc.flags.get("full_name_autofill")
    return not full_name or full_name == (doc.get("title") or "").strip() or full_name == last \
        or full_name == _fop_name(doc)


def _autofill(doc):
    value = (_fop_name(doc) if doc.get("legal_entity_kind") == FOP else None) or doc.get("title") or ""
    doc.full_name = value
    doc.flags.full_name_autofill = value


@on_create(DOCTYPE)
def on_create_organization(doc):
    doc.legal_entity_kind = LE
    doc.deletion_mark = 0


@on_copy(DOCTYPE)
def on_copy_organization(doc, source):
    for field in COPY_CLEARED:
        doc.set(field, None)
    doc.title = (source.get("title") or "") + " (копія)"
    doc.refused_rnokpp = 0
    doc.deletion_mark = 0


@on_change(DOCTYPE, "title")
def on_change_title(doc, row=None):
    if _is_autofilled(doc):
        _autofill(doc)


@on_change(DOCTYPE, "proprietor_name")
def on_change_proprietor_name(doc, row=None):
    if doc.get("legal_entity_kind") == FOP and _is_autofilled(doc):
        _autofill(doc)


@on_change(DOCTYPE, "legal_entity_kind")
def on_change_legal_entity_kind(doc, row=None):
    kind = doc.get("legal_entity_kind")
    pending = doc.flags.pop("pending_legal_entity_kind", None)
    if pending and pending != kind and "confirm" in (forms._CONFIRMED_CONTEXT or []):
        # the confirmed retry arrives with the kind already restored by the declined attempt
        kind = doc.legal_entity_kind = pending
    previous = LE if kind == FOP else FOP
    fields = ("edrpou",) if kind == FOP else FOP_FIELDS + ("refused_rnokpp",)
    if any(doc.get(field) for field in fields):
        try:
            confirm(CONFIRM_KIND)
        except Exception:
            doc.legal_entity_kind = previous
            doc.flags.pending_legal_entity_kind = kind
            raise
    autofilled = _is_autofilled(doc) or (kind == LE and (doc.get("full_name") or "").startswith("ФОП "))
    for field in fields:
        doc.set(field, 0 if field == "refused_rnokpp" else None)
    if autofilled:
        _autofill(doc)


@on_change(DOCTYPE, "refused_rnokpp")
def on_change_refused_rnokpp(doc, row=None):
    if int(doc.get("refused_rnokpp") or 0):
        doc.rnokpp = None
    else:
        doc.passport_series_number = None


@on_change(DOCTYPE, "document_prefix")
def on_change_document_prefix(doc, row=None):
    """Informational: a changed prefix of a saved organization applies to new documents only."""
    if doc.get("__islocal") or doc.is_new() or not doc.name:
        return
    saved = frappe.db.get_value(DOCTYPE, doc.name, "document_prefix")
    if saved is None and not doc.get("document_prefix"):
        return
    if (saved or "") != (doc.get("document_prefix") or ""):
        frappe.msgprint("Зміна префікса діє лише для нових документів")


@choice(DOCTYPE, "main_kved", message="Код КВЕД „{значення}“ не можна обрати: потрібен діючий клас NN.NN")
def main_kved_choice(doc, row=None):
    """Only classes (not groups), active, not marked for deletion."""
    return {"is_group": 0, "is_active": 1, "deletion_mark": 0}


@choice(DOCTYPE, "main_bank_account", message="Банківський рахунок „{значення}“ не можна обрати: потрібен діючий рахунок організації")
def main_bank_account_choice(doc, row=None):
    """Own accounts of this organization, not closed, not marked for deletion."""
    return {"owner_type": "organization", "owner": doc.get("name"), "is_closed": 0, "deletion_mark": 0}


@choice(DOCTYPE, "main_cash_box", message="Каса „{значення}“ не можна обрати: потрібна каса організації")
def main_cash_box_choice(doc, row=None):
    """Cash boxes of this organization, not marked for deletion."""
    return {"organization": doc.get("name"), "deletion_mark": 0}


@choice(DOCTYPE, "own_counterparty", message="Контрагента „{значення}“ не можна обрати: код не збігається з кодом організації або він пов'язаний з іншою організацією")
def own_counterparty_choice(doc, row=None):
    """Counterparties with the organization's code, not linked to another organization."""
    code = None
    if doc.get("legal_entity_kind") == FOP:
        code = None if doc.get("refused_rnokpp") else doc.get("rnokpp")
    else:
        code = doc.get("edrpou")
    filters = {"is_group": 0, "deletion_mark": 0, "edrpou": code or ""}
    linked = frappe.get_all(
        DOCTYPE, filters={"own_counterparty": ("is", "set"), "name": ("!=", doc.get("name") or "")},
        pluck="own_counterparty")
    if linked:
        filters["name"] = ("not in", linked)
    return filters


def suggest_main_account(doc, method=None):
    """after_insert of Bank Account (hooks.py doc_events)."""
    from beeone_app.company.doctype.organization.organization import suggest_main

    suggest_main("Bank Account", doc.name)


def suggest_main_cash_box(doc, method=None):
    """after_insert of Cash Box (hooks.py doc_events)."""
    from beeone_app.company.doctype.organization.organization import suggest_main

    suggest_main("Cash Box", doc.name)
