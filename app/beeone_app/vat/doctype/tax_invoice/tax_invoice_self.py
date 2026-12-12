# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The tax invoice «на себе» / the summary one for the compensating liabilities and the minimum base (T-2836).

Source of truth: docs/пдв/податкова-накладна.md («ПН „на себе“»), docs/бухоблік/проводки-документів.md (ПДВ-1, СЗ-4, ПЗ-3, СМ-5, ВН-9).
A posted write-off, transfer to a department, disposal of an asset or sales shipment may leave the liability Дт 949 Кт 643 (ПКУ ст. 188.1,
198.5). The invoice made on it is a summary one (`operation_kind` «Зведена за місяць», `tax_invoice_kind` «Зведена») with the type of
the reason by the order of the Ministry of Finance No. 1307 (`no_invoice_reason`); its rows are the lines of the entries 949 / 643 of the
document, so the VAT of the invoice is the VAT of the entries, and the posting ПДВ-1 (Дт 643 Кт 641) closes the liability of the document.
"""

import frappe
from frappe import _
from frappe.utils import flt, today

TAX_INVOICE = "Tax Invoice"
SOURCE_TYPES = ("Stock Write-off", "Stock Transfer", "Asset Disposal", "Sales Shipment")


def _lines(document_type, document):
    from beeone_app.ledger.postings.vat import self_vat_lines

    return self_vat_lines(frappe.get_doc(document_type, document))


@frappe.whitelist()
def self_invoice_reasons(source_doctype, source_name):
    """The types of the reason of the invoices «на себе» the posted document still needs (those without an invoice yet)."""
    if source_doctype not in SOURCE_TYPES:
        return []
    from beeone_app.ledger.postings.vat import SELF_REASONS

    done = {
        row[0]
        for row in frappe.db.sql(
            """select t.no_invoice_reason from `tabTax Invoice Base` b join `tabTax Invoice` t on t.name = b.parent
               where b.document_type = %s and b.document = %s and t.docstatus < 2 and t.no_invoice_reason in %s""",
            (source_doctype, source_name, SELF_REASONS),
        )
    }
    return sorted({line["reason"] for line in _lines(source_doctype, source_name) if line.get("reason")} - done)


@frappe.whitelist()
def make_self_invoice(source_doctype, source_name, reason=None):
    """A draft invoice «на себе» of a posted document: one row per line of its liability 949 / 643 with the reason `reason` (the first
    one the document needs when it is not given). The rows keep the VAT rate, the UKTZED code of the item and the exact VAT."""
    if source_doctype not in SOURCE_TYPES:
        frappe.throw(_("Документ-основа не підтримується: {0}").format(source_doctype))
    source = frappe.get_doc(source_doctype, source_name)
    if source.docstatus != 1:
        frappe.throw(_("Документ не проведено"))
    reasons = self_invoice_reasons(source_doctype, source_name)
    if not reasons:
        frappe.throw(_("За документом „{0}“ немає податкового зобов'язання, що чекає на ПН «на себе»").format(source_name))
    reason = reason or reasons[0]
    if reason not in reasons:
        frappe.throw(_("За документом „{0}“ ПН з типом причини „{1}“ не потрібна").format(source_name, reason))
    lines = [line for line in _lines(source_doctype, source_name) if line.get("reason") == reason]

    from beeone_app.vat.doctype.tax_invoice.tax_invoice import accounting_currency, item_fill, round2

    event_date = str(source.get("posting_date") or today())[:10]
    doc = frappe.new_doc(TAX_INVOICE)
    doc.update(
        {
            "operation_kind": "summary_month",
            "tax_invoice_kind": "summary",
            "organization": source.organization,
            "no_invoice_reason": reason,
            "currency": accounting_currency(),
            "invoice_date": event_date,
            "posting_date": event_date,
            "comment": _("ПН «на себе» за документом {0} {1}").format(_(source_doctype), source_name),
        }
    )
    total_base = total_vat = 0
    for line in lines:
        filled = item_fill(line["item"], line.get("vat_rate")) if line.get("item") else {}
        base, vat = flt(round2(line["base"])), flt(line["vat"])
        qty = flt(line.get("qty")) or (1 if line.get("asset") else 0)
        doc.append(
            "items",
            {
                "item": line.get("item"),
                "item_description": filled.get("item_description") or "{0} {1}".format(line.get("content") or "", line.get("asset") or "").strip(),
                "uktzed_code": filled.get("uktzed_code"),
                "uom": filled.get("uom"),
                "qty": qty or None,
                "price": round(base / qty, 4) if qty else None,
                "vat_rate": line["vat_rate"],
                "base": base,
                "vat_amount": vat,
                "total": round(base + vat, 2),
                "event_document_type": source_doctype,
                "event_document": source_name,
            },
        )
        total_base, total_vat = total_base + base, total_vat + vat
    doc.append(
        "bases",
        {
            "document_type": source_doctype,
            "document": source_name,
            "document_date": source.get("posting_date"),
            "document_amount": round(total_base + total_vat, 2),
            "document_vat": round(total_vat, 2),
        },
    )
    return doc
