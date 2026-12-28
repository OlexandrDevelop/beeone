# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Shipment as a basis: Tax Invoice, Cash Receipt, Bank Receipt (PRD-073).

Source of truth: docs/продажі/видаткова-накладна.md («Введення на підставі»). The Tax Invoice takes the counterparty,
the contract and the rows with VAT (П2); the receipts take the counterparty, the contract, the organization, the
settlement currency and the unpaid remainder of the debt under the shipment. Only a posted shipment is a basis; the
created documents are neither posted nor numbered. The Warehouse Issue Order is created by the command of the
subsystem `склад` (`warehouse_issue_order.make_from_basis`, SKL-072), registered for Sales Shipment in
`beeone_app/inventory/platform.py`. The pairs of this module are registered in `beeone_app/sales/platform.py` (`BASIS`).
"""

from decimal import Decimal

import frappe

from beeone_app.products.units import classifier_unit
from beeone_app.sales.doctype.customer_order import pricing

SHIPMENT = "Sales Shipment"
TAX_INVOICE = "Tax Invoice"
SETTLEMENTS = "Customer Settlements"
BY_DOCUMENTS = "by_documents"
EPSILON = Decimal("0.005")


def _shipment(source_name):
    shipment = frappe.get_doc(SHIPMENT, source_name)
    if shipment.docstatus != 1:
        frappe.throw("Видаткову накладну не проведено")
    return shipment


def unpaid_balance(shipment) -> Decimal:
    """Unpaid remainder of the debt under the shipment in the settlement currency of the contract.

    The balance of the register «Розрахунки з покупцями» of the kind «Борг»: by the shipment under `by_documents`,
    by the contract under `by_contract`.
    """
    if not shipment.get("contract"):
        return Decimal(0)
    mode = frappe.db.get_value("Counterparty Contract", shipment.contract, "settlement_mode")
    conditions = [
        "`organization` = %(organization)s",
        "`counterparty` = %(counterparty)s",
        "`contract` = %(contract)s",
        "`settlement_type` = 'debt'",
    ]
    values = {
        "organization": shipment.get("organization"),
        "counterparty": shipment.get("counterparty"),
        "contract": shipment.contract,
    }
    if mode == BY_DOCUMENTS:
        conditions += ["`settlement_document_type` = %(kind)s", "`settlement_document` = %(document)s"]
        values.update(kind=SHIPMENT, document=shipment.name)
    total = frappe.db.sql(
        f"select coalesce(sum(`amount_currency`), 0) from `tab{SETTLEMENTS}` where {' and '.join(conditions)}",
        values,
    )[0][0]
    return pricing._dec(total)


def _receipt(target, source_name):
    shipment = _shipment(source_name)
    if shipment.get("operation_kind") != "sale":
        frappe.throw("Надходження доступне лише для виду операції „Продаж“")
    balance = unpaid_balance(shipment)
    if balance <= EPSILON:
        frappe.throw(f"За накладною „{shipment.name}“ немає суми до оплати")
    currency = None
    if shipment.get("contract"):
        currency = frappe.db.get_value("Counterparty Contract", shipment.contract, "settlement_currency")
    doc = frappe.new_doc(target)
    doc.operation_kind = "customer_payment"
    doc.organization = shipment.get("organization")
    doc.counterparty = shipment.get("counterparty")
    doc.currency = currency or shipment.get("currency")
    doc.document_amount = float(balance.quantize(Decimal("0.01")))
    meta = frappe.get_meta(target)
    if meta.has_field("contract"):
        doc.contract = shipment.get("contract")
    if shipment.get("business_line") and meta.has_field("business_line"):
        doc.business_line = shipment.business_line
    return doc


@frappe.whitelist()
def make_cash_receipt(source_name):
    return _receipt("Cash Receipt", source_name)


@frappe.whitelist()
def make_bank_receipt(source_name):
    return _receipt("Bank Receipt", source_name)


def tax_invoice_rows(shipment) -> list[dict]:
    """One element per row of the shipment: item, uom, qty, price, amount, vat_rate, vat_amount."""
    if isinstance(shipment, str):
        shipment = frappe.get_doc(SHIPMENT, shipment)
    return [
        {
            "item": row.get("item"),
            "uom": classifier_unit(row),
            "qty": row.get("qty"),
            "price": row.get("price"),
            "amount": row.get("amount"),
            "vat_rate": row.get("vat_rate"),
            "vat_amount": row.get("vat_amount"),
        }
        for row in shipment.get("inventory") or []
        if row.get("item")
    ]


@frappe.whitelist()
def make_tax_invoice(source_name):
    shipment = _shipment(source_name)
    if shipment.get("vat_taxation") != "taxable":
        frappe.throw("Накладна не оподатковується ПДВ")
    _check_not_issued(shipment)
    doc = frappe.new_doc(TAX_INVOICE)
    doc.operation_kind = "shipment"
    doc.organization = shipment.get("organization")
    doc.counterparty = shipment.get("counterparty")
    doc.contract = shipment.get("contract")
    doc.currency = shipment.get("currency")
    doc.base_document_type = SHIPMENT
    doc.base_document = shipment.name
    # A1: the header (the first event, the buyer, the dates), the rows with description and UKTZED code — as the form fills them
    from beeone_app.vat.doctype.tax_invoice.tax_invoice_form import fill_by_base

    fill_by_base(doc)
    if not doc.get("items"):
        frappe.throw(f"За документом „{shipment.name}“ податкову накладну вже виписано повністю")
    return doc


def _check_not_issued(shipment):
    """T-2564: a shipment whose first event is already covered by posted tax invoices (also those moved from 1С) gives no
    new invoice — the message comes at once, not at the posting of an empty draft."""
    from beeone_app.vat.doctype.tax_invoice.tax_invoice import _register_rest

    rest = _register_rest(shipment.organization, SHIPMENT, shipment.name)
    if not rest:
        return
    received = sum(entry[0] for entry in rest.values())
    spent = sum(entry[1] for entry in rest.values())
    if received - spent <= float(EPSILON):
        frappe.throw(f"За документом „{shipment.name}“ податкову накладну вже виписано повністю")
