# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Purchase Receipt as a basis of an Incoming Tax Invoice (T-2565).

Source of truth: docs/пдв/вхідна-податкова-накладна.md («Введення на підставі»: організація, контрагент, договір, рядки,
документ закупівлі) and docs/закупівлі/прибуткова-накладна.md. The rows are the taxable rows of the goods, the expenses
and the assets of the receipt: base without VAT (a receipt with the prices with VAT gives base = total − VAT), the
price = base / qty. The number of the supplier's invoice and its ERPN registration are entered by hand.
"""

import frappe
from frappe.utils import flt

RECEIPT = "Purchase Receipt"
INVOICE = "Incoming Tax Invoice"


def _not_object(vat_rate):
    """A row the incoming invoice does not carry: no rate, «Не об'єкт» or «Звільнено» (only taxable supplies)."""
    return not vat_rate or frappe.db.get_value("VAT Rate", vat_rate, "vat_kind") != "taxable"


def _check_not_covered(receipt):
    """The receipt has a first event «received» not yet covered by posted incoming invoices."""
    rest, found = frappe.db.sql(
        """select coalesce(sum(vat_amount), 0), count(*) from `tabVAT First Event`
           where organization = %s and direction = 'received' and event_document_type = %s and event_document = %s""",
        (receipt.organization, RECEIPT, receipt.name),
    )[0]
    if found and flt(rest) <= 0:
        frappe.throw(f"За документом „{receipt.name}“ вже отримано ПН на всю суму")


def _row(description, qty, base, vat_rate, vat_amount, idx, uktzed=None):
    qty = flt(qty) or 1
    return {
        "item_description": (description or "")[:140],
        "uktzed_code": uktzed,
        "qty": qty,
        "price": round(base / qty, 4),
        "vat_rate": vat_rate,
        "base": flt(base, 2),
        "vat_amount": flt(vat_amount, 2),
        "purchase_row": idx,
    }


def invoice_rows(receipt):
    from beeone_app.vat.doctype.tax_invoice.tax_invoice import item_fill

    rows = []
    for r in receipt.get("inventory") or []:
        if _not_object(r.vat_rate):
            continue
        filled = item_fill(r.item, r.vat_rate) if r.get("item") else {}
        base = flt(r.total) - flt(r.vat_amount)
        rows.append(_row(filled.get("item_description") or r.item, r.qty, base, r.vat_rate, r.vat_amount, r.idx, filled.get("uktzed_code")))
    for r in receipt.get("expenses") or []:
        if _not_object(r.vat_rate):
            continue
        title = r.get("content") or frappe.db.get_value("Income Expense Item", r.get("income_expense_item"), "title")
        rows.append(_row(title, r.qty, flt(r.total) - flt(r.vat_amount), r.vat_rate, r.vat_amount, r.idx))
    for r in receipt.get("assets") or []:
        if _not_object(r.vat_rate):
            continue
        title = r.get("content") or frappe.db.get_value("Fixed Asset", r.get("asset"), "title") or r.get("asset")
        rows.append(_row(title, 1, flt(r.total) - flt(r.vat_amount), r.vat_rate, r.vat_amount, r.idx))
    return rows


@frappe.whitelist()
def make_incoming_tax_invoice(source_name):
    """A posted Purchase Receipt → draft Incoming Tax Invoice: organization, supplier, contract, rows, the receipt as the
    purchase document."""
    receipt = frappe.get_doc(RECEIPT, source_name)
    receipt.check_permission("read")
    frappe.has_permission(INVOICE, "create", throw=True)
    if receipt.docstatus != 1:
        frappe.throw("Прибуткову накладну не проведено")
    if receipt.get("vat_taxation") != "taxable":
        frappe.throw("Прибуткова накладна не оподатковується ПДВ")
    if not frappe.db.get_value("Counterparty", receipt.counterparty, "itn"):
        title = frappe.db.get_value("Counterparty", receipt.counterparty, "counterparty_name") or receipt.counterparty
        frappe.throw(f"Постачальник „{title}“ не платник ПДВ (немає ІПН): вхідна податкова накладна не складається")
    _check_not_covered(receipt)
    rows = invoice_rows(receipt)
    if not rows:
        frappe.throw(f"У документі „{receipt.name}“ немає рядків з ПДВ")
    doc = frappe.new_doc(INVOICE)
    doc.operation_kind = "invoice"
    doc.organization = receipt.organization
    doc.counterparty = receipt.counterparty
    doc.contract = receipt.contract
    doc.purchase_document_type = RECEIPT
    doc.purchase_document = receipt.name
    doc.currency = receipt.currency
    doc.exchange_rate = receipt.get("exchange_rate") or 1
    doc.credit_kind = "full"
    # the invoice of the supplier is usually made on the day of the shipment: its number and registration come by hand
    doc.supplier_invoice_date = receipt.get("supplier_date") or receipt.posting_date
    for row in rows:
        doc.append("items", row)
    from beeone_app.vat.doctype.incoming_tax_invoice.incoming_tax_invoice_form import calc_totals

    calc_totals(doc)
    return doc
