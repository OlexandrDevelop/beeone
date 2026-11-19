# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Card Payment: create on the basis of a Customer Order, Sales Invoice for Payment, Sales Shipment, Customer Return;
create a Bank Receipt («Від еквайрера») from a Card Payment; the command «Заповнити за рахунком» (GRO-225).

Source of truth: docs/гроші/операція-з-платіжною-карткою.md (sections «Введення на підставі», «Поведінка полів»,
«Форми»). The amount is the remainder to pay (А3): the order — by the plan of the payments (Payment Calendar), the
invoice — by «Invoices for Payment Register», the shipment — the debt by «Customer Settlements». The expected credit
of the Bank Receipt is А6 (card_payment_amounts.expected_credit).
"""

import frappe

from hivefirm.money.doctype.card_payment import card_payment_form as form

TARGET = "Card Payment"
LABEL = "Операція з платіжною карткою"
RECEIPT_LABEL = "Надходження на рахунок"
MODULE = "hivefirm.money.doctype.card_payment.card_payment_basis"
MESSAGE_NOT_POSTED = "Документ-підстава не проведений"
MESSAGE_PAID = "Документ-підстава вже повністю оплачено"
MESSAGE_NOT_RECEIPT_KIND = "Надходження на рахунок створюється лише з оплати від покупця"
MESSAGE_NOT_DRAFT = "Рахунок можна додати лише в непроведений документ"
MESSAGE_NO_INVOICE = "Виберіть рахунок на оплату"
MESSAGE_EMPTY_INVOICE = "За рахунком {0} немає залишку до оплати"

# (source, method, kind)
SOURCES = (
    ("Customer Order", "make_from_customer_order"),
    ("Sales Invoice for Payment", "make_from_invoice"),
    ("Sales Shipment", "make_from_shipment"),
    ("Customer Return", "make_from_customer_return"),
)


def basis_entries() -> list[dict]:
    """Rows of the platform `BASIS`: four sales documents → Card Payment; Card Payment → Bank Receipt."""
    args = {"source_name": "{name}"}
    entries = [
        {"source": source, "target": TARGET, "label": LABEL, "method": f"{MODULE}.{method}", "args": args, "submitted": 1}
        for source, method in SOURCES
    ]
    entries.append(
        {
            "source": TARGET,
            "target": "Bank Receipt",
            "label": RECEIPT_LABEL,
            "method": f"{MODULE}.make_bank_receipt",
            "args": args,
            "submitted": 1,
            "when": {"operation_kind": ["customer_payment"]},
        }
    )
    return entries


def _load(doctype, name):
    doc = frappe.get_doc(doctype, name)
    if doc.docstatus != 1:
        frappe.throw(MESSAGE_NOT_POSTED)
    return doc


def _order_remainder(order) -> float:
    """А3: the plan of the order minus the paid; an order without a plan: its amount minus the advances received."""
    from hivefirm.money.doctype.cash_receipt.cash_receipt_form import order_balance

    if frappe.db.exists("Payment Calendar", {"planning_document": order.name}):
        return order_balance(order.name)
    paid = frappe.db.sql(
        """select coalesce(sum(case when direction = 'receipt' then amount_currency else -amount_currency end), 0)
        from `tabCustomer Settlements` where customer_order = %s and settlement_type = 'advance'""",
        (order.name,),
    )[0][0]
    return float(order.document_amount or 0) - float(paid or 0)


def _new_card_payment(basis, kind):
    """A draft Card Payment: the defaults of the creation, the header of the basis, the current date and time."""
    doc = frappe.new_doc(TARGET)
    form.on_create_card_payment(doc)
    doc.operation_kind = kind
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = basis.organization
    doc.counterparty = basis.counterparty
    # the only active agreement of the organization, else the one of the retail point of the user (as at creation)
    doc.acquiring_terminal = form.default_terminal(basis.organization)
    form._apply_terminal(doc)
    doc.cash_flow_item = form.default_cash_flow_item(kind)
    return doc


def _add_row(doc, basis, amount, **links):
    """The row of the payment: the contract and the VAT rate of the basis, the amounts by А2, А5; a zero remainder is refused."""
    amount = round(frappe.utils.flt(amount), 2)
    if amount <= 0:
        frappe.throw(MESSAGE_PAID)
    row = doc.append(form.TABLE, {"contract": basis.contract, "payment_amount": amount, **links})
    form._settlement_type_by_contract(row)
    form._fill_vat_rate(doc, row)
    form._renumber(doc)
    form._recalculate_rows(doc)
    form._calculate_amount(doc)
    return row


def _remainder_row(doc, basis_type, basis, remainder):
    """The links of the row by the kind of the basis; the order of an invoice or a shipment is carried over (А3)."""
    links = {}
    if basis_type == "Customer Order":
        links = {"order_type": basis_type, "order": basis.name}
    elif basis_type == "Sales Invoice for Payment":
        links = {"invoice_type": basis_type, "invoice": basis.name}
    elif basis_type == "Sales Shipment":
        links = {"settlement_document_type": basis_type, "settlement_document": basis.name, "settlement_type": "debt"}
    order = basis.get("customer_order") if basis_type != "Customer Order" else None
    if order:
        links.update({"order_type": "Customer Order", "order": order})
    return _add_row(doc, basis, remainder, **links)


def _build(basis_type, basis, remainder):
    doc = _new_card_payment(basis, "customer_payment")
    _remainder_row(doc, basis_type, basis, remainder)
    return doc


@frappe.whitelist()
def make_from_customer_order(source_name):
    order = _load("Customer Order", source_name)
    return _build("Customer Order", order, _order_remainder(order))


@frappe.whitelist()
def make_from_invoice(source_name):
    from hivefirm.money.doctype.cash_receipt.cash_receipt_form import invoice_balance

    invoice = _load("Sales Invoice for Payment", source_name)
    return _build("Sales Invoice for Payment", invoice, invoice_balance(invoice.name))


@frappe.whitelist()
def make_from_shipment(source_name):
    shipment = _load("Sales Shipment", source_name)
    return _build("Sales Shipment", shipment, form._settlement_document_debt("Sales Shipment", shipment.name))


@frappe.whitelist()
def make_from_customer_return(source_name):
    """The kind «Повернення покупцю»: the contract, the amount of the return, the return as the settlement document."""
    ret = _load("Customer Return", source_name)
    doc = _new_card_payment(ret, "customer_refund")
    _add_row(
        doc,
        ret,
        ret.document_amount,
        settlement_document_type="Customer Return",
        settlement_document=ret.name,
        settlement_type="debt",
    )
    return doc


@frappe.whitelist()
def fill_by_invoice(doc, invoice=None):
    """«Заповнити за рахунком»: adds a row of the chosen invoice for payment with the remainder above zero.

    The result is the document as a dict for the form.
    """
    from hivefirm.money.doctype.cash_receipt.cash_receipt_form import invoice_balance

    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if isinstance(doc, dict):
        doc = frappe.get_doc(doc)
    frappe.has_permission(TARGET, "write", throw=True)
    if doc.get("docstatus") == 1:
        frappe.throw(MESSAGE_NOT_DRAFT)
    if not invoice:
        frappe.throw(MESSAGE_NO_INVOICE)
    basis = _load("Sales Invoice for Payment", invoice)
    remainder = invoice_balance(basis.name)
    if remainder <= form.EPSILON:
        frappe.throw(MESSAGE_EMPTY_INVOICE.format(basis.name))
    if not doc.get("counterparty"):
        doc.counterparty = basis.counterparty
    links = {"invoice_type": "Sales Invoice for Payment", "invoice": basis.name}
    if basis.get("customer_order"):
        links.update({"order_type": "Customer Order", "order": basis.customer_order})
    _add_row(doc, basis, remainder, **links)
    return doc.as_dict()


@frappe.whitelist()
def make_bank_receipt(source_name):
    """Bank Receipt «Від еквайрера»: the agreement, a row for this operation, the payments, the commission by the rate
    of the agreement, the credited amount = the expected one (А6)."""
    from hivefirm.money.doctype.bank_receipt import bank_receipt_form as receipt_form
    from hivefirm.money.doctype.card_payment.card_payment_amounts import commission

    operation = _load(TARGET, source_name)
    if operation.operation_kind != "customer_payment":
        frappe.throw(MESSAGE_NOT_RECEIPT_KIND)
    doc = frappe.new_doc("Bank Receipt")
    receipt_form.on_create_bank_receipt(doc)
    doc.operation_kind = "from_acquirer"
    doc.organization = operation.organization
    doc.acquiring_terminal = operation.acquiring_terminal
    values = frappe.db.get_value(
        "Acquiring Terminal", operation.acquiring_terminal, ["bank_account", "currency"], as_dict=True
    )
    doc.bank_account = (values and values.bank_account) or doc.bank_account
    doc.currency = (values and values.currency) or operation.currency
    receipt_form._apply_rate(doc)
    doc.cash_flow_item = receipt_form.default_cash_flow_item("from_acquirer")
    payments = round(float(operation.document_amount or 0), 2)
    balance = receipt_form._settlement_balances(operation.acquiring_terminal, [operation.name]).get(operation.name)
    if balance is not None:
        payments = round(balance, 2)
    withheld = frappe.db.get_value("Acquiring Terminal", operation.acquiring_terminal, "commission_withheld")
    percent = frappe.db.get_value("Acquiring Terminal", operation.acquiring_terminal, "commission_percent")
    fee = float(commission(payments, percent)) if withheld else 0.0
    doc.append(
        "acquiring_details",
        {
            "card_operation": operation.name,
            "payments_amount": payments,
            "commission_amount": fee,
            "credited_amount": round(payments - fee, 2),
        },
    )
    receipt_form.calculate_totals_bank_receipt(doc)
    return doc
