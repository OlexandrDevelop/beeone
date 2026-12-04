# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Order on the basis of a Supplier Invoice for Payment, a Purchase Receipt, a Supplier Order, a Payment Request
and a Payroll Statement (GRO-208); Payment Order → Bank Payment is registered by the Bank Payment (GRO-171).

Source: docs/гроші/платіжне-доручення.md («Введення на підставі»; «Поведінка полів» — заповнення на підставі).
The new order is not saved: it is «Підготовлено», dated today; the amount is the remainder to pay of the basis (the
same А3 as in the table «Розшифровка платежу»); a fully paid basis does not give an order.
"""

import frappe

TARGET = "Payment Order"
MODULE = "beeone_app.money.doctype.payment_order.payment_order_basis"
LABEL = "Платіжне доручення"
INVOICE = "Supplier Invoice for Payment"
RECEIPT = "Purchase Receipt"
ORDER = "Supplier Order"
REQUEST = "Payment Request"
SHEET = "Payroll Statement"
SOURCES = (
    (INVOICE, "make_from_supplier_invoice", {"submitted": 1}),
    (RECEIPT, "make_from_purchase_receipt", {"submitted": 1}),
    (ORDER, "make_from_supplier_order", {"submitted": 1}),
    (REQUEST, "make_from_payment_request", {}),
    (SHEET, "make_from_payroll_sheet", {"when": {"state": ["approved", "partially_paid"]}}),
)

MESSAGE_PAID = "Документ-підстава вже повністю оплачено"
MESSAGE_NOT_POSTED = "Документ-підстава не проведений"


def basis_entries() -> list[dict]:
    """Rows of the platform `BASIS`: the five sources → Payment Order."""
    return [
        {"source": source, "target": TARGET, "label": LABEL, "method": f"{MODULE}.{method}", "args": {"source_name": "{name}"}, **extra}
        for source, method, extra in SOURCES
    ]


def _posted(doctype, name):
    doc = frappe.get_doc(doctype, name)
    if doc.docstatus != 1:
        frappe.throw(MESSAGE_NOT_POSTED)
    return doc


def _form():
    # imported on use: the platform registry imports this module while beeone_app.money.platform is still loading
    from beeone_app.money.doctype.payment_order import payment_order_form

    return payment_order_form


def _new_order(kind, organization, currency=None):
    """A draft order with the creation defaults of the header (payer account, currency, item, priority)."""
    from beeone_app.money.doctype.bank_payment.bank_payment import _account_for

    form = _form()
    today = frappe.utils.nowdate()
    doc = frappe.new_doc(TARGET)
    doc.operation_kind = kind
    doc.organization = organization
    doc.posting_date = today
    doc.payment_date = today
    doc.order_state = form.STATE_PREPARED
    doc.payment_priority = form.DEFAULT_PRIORITY
    doc.purpose_manual = 0
    doc.bank_account = _account_for(organization, currency)
    doc.currency = (frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.bank_account else None) or currency
    doc.cash_flow_item = form.default_cash_flow_item(kind)
    return doc


def _basis_vat_rate(basis):
    """The rate of the document, else the one rate of all its rows."""
    if frappe.get_meta(basis.doctype).has_field("vat_rate") and basis.get("vat_rate"):
        return basis.vat_rate
    rates = {row.get("vat_rate") for row in basis.get("items") or [] if row.get("vat_rate")}
    return rates.pop() if len(rates) == 1 else None


def _supplier_order(basis, amount, cash_flow_item=None, purpose=None):
    """The shared part: the header of the basis, one row of the table with the contract, the document and the VAT."""
    form = _form()
    amount = round(float(amount or 0), 2)
    if amount <= 0:
        frappe.throw(MESSAGE_PAID)
    doc = _new_order("supplier_payment", basis.organization, basis.get("currency"))
    doc.counterparty = basis.counterparty
    row = doc.append(
        "payment_details",
        {"contract": basis.get("contract"), "basis_document_type": basis.doctype, "basis_document": basis.name, "payment_amount": amount},
    )
    form._fill_single_contract(doc, row)
    if frappe.get_meta(basis.doctype).has_field("vat_rate") or basis.get("items"):
        row.vat_rate = _basis_vat_rate(basis)
    form._row_vat_default(doc, row)
    form._recalculate_row_vat(row)
    form.calculate_payment_details_totals(doc)
    form._fill_counterparty_account(doc, row.contract)
    if cash_flow_item:
        doc.cash_flow_item = cash_flow_item
    if purpose:
        doc.payment_purpose = purpose
        doc.purpose_manual = 1
    else:
        form.rebuild_purpose(doc)
    return doc


def _balance(doctype, name):
    return _form().basis_balance(frappe._dict(operation_kind="supplier_payment"), doctype, name)


@frappe.whitelist()
def make_from_supplier_invoice(source_name):
    invoice = _posted(INVOICE, source_name)
    return _supplier_order(invoice, _balance(INVOICE, invoice.name))


@frappe.whitelist()
def make_from_purchase_receipt(source_name):
    receipt = _posted(RECEIPT, source_name)
    return _supplier_order(receipt, _balance(RECEIPT, receipt.name))


@frappe.whitelist()
def make_from_supplier_order(source_name):
    order = _posted(ORDER, source_name)
    return _supplier_order(order, _balance(ORDER, order.name))


@frappe.whitelist()
def make_from_payment_request(source_name):
    """The remainder of the request (amount minus paid); the cash flow item and the purpose are those of the request."""
    from beeone_app.money.doctype.bank_payment.bank_payment_form import payment_request_balance

    request = frappe.get_doc(REQUEST, source_name)
    return _supplier_order(
        request,
        payment_request_balance(request.name),
        request.get("cash_flow_item"),
        request.get("payment_purpose"),
    )


@frappe.whitelist()
def make_from_payroll_sheet(source_name):
    """Kind «Виплата зарплати»: the sheet and the amount to pay out (total minus paid)."""
    form = _form()
    sheet = frappe.get_doc(SHEET, source_name)
    amount = form._sheet_balance(sheet.name)
    if amount <= 0:
        frappe.throw(MESSAGE_PAID)
    doc = _new_order("payroll", sheet.organization)
    doc.payroll_sheet = sheet.name
    doc.document_amount = amount
    form.rebuild_purpose(doc)
    return doc
