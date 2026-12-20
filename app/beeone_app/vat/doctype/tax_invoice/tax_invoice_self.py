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


# ------------------------------------------------------------------ T-3030: the purchase without the right to the credit

# `Incoming Tax Invoice.non_credit_use` -> `no_invoice_reason` of the invoice «на себе» (ПКУ ст. 198.5, 201.1; Порядок № 1307, п. 11):
# 08 the operations out of the scope of the VAT, 09 the exempt ones
NON_CREDIT_REASONS = {"not_object": "non_object_operations", "exempt": "exempt_operations"}


@frappe.whitelist()
def make_non_credit_self_invoice(incoming):
    """A draft invoice «на себе» of a posted registered incoming tax invoice with `credit_kind` «none»: one row per row of the
    incoming invoice (the base and the VAT as they are), the reason 08 or 09 by `non_credit_use` of the incoming invoice. The
    use is the user's decision (the purchase for the exempt or for the out-of-scope operations), so it is not guessed."""
    source = frappe.get_doc("Incoming Tax Invoice", incoming)
    if source.docstatus != 1 or not source.get("erpn_reg_number"):
        frappe.throw(_("Вхідну ПН не проведено або не зареєстровано в ЄРПН"))
    if source.get("credit_kind") != "none":
        frappe.throw(_("ПН «на себе» за ПКУ ст. 198.5 складається лише для ПН без права на кредит"))
    reason = NON_CREDIT_REASONS.get(source.get("non_credit_use") or "")
    if not reason:
        frappe.throw(_("Вкажіть призначення придбання без права на кредит: звільнені операції (09) чи операції поза об'єктом (08)"))
    exists = frappe.db.sql(
        """select t.name from `tabTax Invoice Item` i join `tabTax Invoice` t on t.name = i.parent
           where t.docstatus < 2 and t.no_invoice_reason in %s and i.event_document_type = 'Incoming Tax Invoice'
             and i.event_document = %s limit 1""",
        (tuple(NON_CREDIT_REASONS.values()), incoming),
    )
    if exists:
        frappe.throw(_("За вхідною ПН „{0}“ уже складено ПН «на себе» {1}").format(incoming, exists[0][0]))

    from beeone_app.vat.doctype.tax_invoice.tax_invoice import accounting_currency, round2

    # the liability is in the tax period of the credit it compensates (ПКУ ст. 198.5): the credit period of the incoming invoice
    event_date = str(source.tax_period_start())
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
            "comment": _("ПН «на себе» за вхідною ПН {0} (ст. 198.5 ПКУ)").format(incoming),
        }
    )
    total_base = total_vat = 0
    rate = flt(source.get("exchange_rate")) or 1
    for row in source.get("items") or []:
        base, vat = flt(round2(flt(row.base) * rate)), flt(round2(flt(row.vat_amount) * rate))
        if not (base or vat):
            continue
        doc.append(
            "items",
            {
                "item_description": row.get("item_description"),
                "uktzed_code": row.get("uktzed_code"),
                "qty": row.get("qty") or None,
                "vat_rate": row.vat_rate,
                "base": base,
                "vat_amount": vat,
                "total": round(base + vat, 2),
                "event_document_type": "Incoming Tax Invoice",
                "event_document": incoming,
            },
        )
        total_base, total_vat = total_base + base, total_vat + vat
    doc.append(
        "bases",
        {
            "document_type": "Incoming Tax Invoice",
            "document": incoming,
            "document_date": source.get("erpn_reg_date"),
            "document_amount": round(total_base + total_vat, 2),
            "document_vat": round(total_vat, 2),
        },
    )
    return doc
