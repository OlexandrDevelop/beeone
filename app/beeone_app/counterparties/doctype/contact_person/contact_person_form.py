# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header behavior of the Contact Person: name, counterparty, position, role, birth date, comment
(KNT-031), is_main and deletion_mark (KNT-032); FND-004, FND-005.

Source of truth: docs/контрагенти/контактні-особи.md, "Поведінка полів › Шапка"
(ПІБ, Контрагент (власник), Посада, Роль, Дата народження, Коментар).
"""

import frappe
from frappe.utils import getdate, nowdate

from beeone_app.counterparties.contacts import default_is_main
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Contact Person"
COPIED = ("contact_name", "counterparty", "position", "contact_role", "birth_date", "comment")


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _context(doc):
    flags = _get(doc, "flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _is_new(doc):
    if hasattr(doc, "is_new"):
        return bool(doc.is_new())
    return not _get(doc, "creation")


def _context_counterparty(context):
    """Counterparty of the card / list filter, else the counterparty of the calling document."""
    document = context.get("document")
    document_counterparty = document.get("counterparty") if isinstance(document, dict) else None
    return context.get("counterparty") or context.get("document_counterparty") or document_counterparty or None


def _default_is_main(counterparty):
    """is_main by the rule default_is_main(counterparty) of KNT-032 (docs, field "Основна")."""
    return int(default_is_main(counterparty))


@on_create(DOCTYPE)
def on_create_contact_person(doc):
    """Empty fields; the name from quick create; the owner from the card, list filter or document."""
    context = _context(doc)
    doc.contact_name = (context.get("contact_name") or "").strip()
    doc.counterparty = _context_counterparty(context)
    doc.position = ""
    doc.contact_role = ""
    doc.birth_date = None
    doc.comment = ""
    doc.deletion_mark = 0
    doc.is_main = _default_is_main(doc.counterparty)


@on_copy(DOCTYPE)
def on_copy_contact_person(doc, source):
    for field in COPIED:
        doc.set(field, _get(source, field))
    doc.is_main = 0
    doc.deletion_mark = 0


@on_change(DOCTYPE, "contact_name")
def on_change_contact_name(doc, row=None):
    doc.contact_name = (_get(doc, "contact_name", "") or "").strip()


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    """Before the first save is_main is recomputed for the new owner."""
    if _is_new(doc):
        doc.is_main = _default_is_main(_get(doc, "counterparty"))


@on_change(DOCTYPE, "deletion_mark")
def on_change_deletion_mark(doc, row=None):
    """A marked person is not main; no replacement is assigned."""
    if int(_get(doc, "deletion_mark", 0) or 0):
        doc.is_main = 0


def list_bold_fields():
    """In the list the main person is shown in bold."""
    return {"is_main": {"bold_if": 1}}


@choice(DOCTYPE, "counterparty", message="„{значення}“ — група контрагентів, вибрати можна лише елемент")
def choose_counterparty(doc, row=None):
    # RLS by access groups is applied by the platform User Permissions
    return {"is_group": 0, "deletion_mark": 0}


def read_only_fields(doc):
    """The owner is fixed when opened from the counterparty card and after the first save."""
    fixed = int(_context(doc).get("counterparty_fixed") or 0)
    return ["counterparty"] if fixed or not _is_new(doc) else []


def field_limits(doc=None, fieldname=None):
    """Selection limits: the birth date is not later than today."""
    limits = {"birth_date": {"max_date": str(getdate(nowdate()))}}
    return limits.get(fieldname, {}) if fieldname else limits
