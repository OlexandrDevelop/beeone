# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ledger Operation: command «Сторнувати» and «Заповнити за шаблоном» (BUH-106).

Source of truth: docs/бухоблік/операція-бухгалтерська.md (Введення на підставі; Відкриті питання).
The document has no entries on the basis (the `BASIS` of the ledger platform has none for it). A template is an earlier
posted operation of the same organization: the docs have no separate catalogue of typical operations.
"""

import frappe
from frappe.utils import flt, nowdate, nowtime

from beeone_app.ledger.doctype.ledger_operation.ledger_operation import SIDES

OPERATION = "Ledger Operation"
ENTRIES = "entries"
STORNO_PREFIX = "Сторно: "
NEGATED = ("amount", "qty_dr", "qty_cr", "currency_amount_dr", "currency_amount_cr")
SERVICE = (
    "name",
    "owner",
    "creation",
    "modified",
    "modified_by",
    "docstatus",
    "idx",
    "parent",
    "parentfield",
    "parenttype",
    "doctype",
)


def _entry_values(row, negate=False):
    """Values of a row of «Проводки» without the service columns; the sums and quantities change sign on `negate`."""
    values = {key: value for key, value in row.as_dict().items() if key not in SERVICE}
    if negate:
        for field in NEGATED:
            values[field] = -flt(values.get(field)) or 0
    return values


def _posted(name):
    doc = frappe.get_doc(OPERATION, name)
    if doc.docstatus != 1:
        frappe.throw("Документ не проведено")
    return doc


@frappe.whitelist()
def storno(name):
    """Command «Сторнувати»: a new draft of the same organization, same rows with sums, quantities and currency sums × −1."""
    source = _posted(name)
    frappe.has_permission(OPERATION, "create", throw=True)
    doc = frappe.new_doc(OPERATION)
    doc.organization = source.organization
    doc.posting_date = nowdate()
    doc.posting_time = nowtime()
    doc.operation_content = f"{STORNO_PREFIX}{source.operation_content}"
    for row in source.get(ENTRIES) or []:
        doc.append(ENTRIES, _entry_values(row, negate=True))
    doc.insert()
    return doc


def fill_from_template(doc, source):
    """Command «Заповнити за шаблоном»: the rows and `operation_content` of a posted operation of the same organization."""
    if isinstance(source, str):
        source = _posted(source)
    elif source.docstatus != 1:
        frappe.throw("Документ не проведено")
    if source.organization != doc.organization:
        frappe.throw(f"Операція «{source.name}» належить іншій організації")
    doc.operation_content = source.operation_content
    doc.set(ENTRIES, [])
    for row in source.get(ENTRIES) or []:
        doc.append(ENTRIES, _entry_values(row))
    doc.document_amount = flt(sum(flt(row.amount) for row in doc.get(ENTRIES)), 2)
    return doc


@frappe.whitelist()
def fill_from_template_command(doc, source):
    """Form command: returns the document filled by the template for the form to take."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if not isinstance(doc, frappe.model.document.Document):
        doc = frappe.get_doc(doc)
    if not doc.get("organization"):
        frappe.throw("Не заповнено поле «Організація»")
    return fill_from_template(doc, source)


@frappe.whitelist()
def template_sources(organization):
    """Posted operations of `organization` offered by the command; operations of other organizations are not offered."""
    return frappe.get_all(
        OPERATION,
        filters={"organization": organization, "docstatus": 1},
        fields=["name", "posting_date", "operation_content"],
        order_by="posting_date desc, posting_time desc",
        limit=50,
    )
