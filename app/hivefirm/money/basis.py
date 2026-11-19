# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Request on the basis of the purchase documents (GRO-237): the shared part.

Source of truth: docs/гроші/заявка-на-витрачання-коштів.md (section «Введення на підставі», the fields filled on the
basis). The three entry points (Supplier Invoice for Payment, Supplier Order, Purchase Receipt) are in
doctype/payment_request/payment_request_basis.py; here are the registration in the platform `BASIS` and the parts the
three of them share: the checks of the basis, the defaults of the new request and the warning about the earlier requests.
"""

import frappe

TARGET = "Payment Request"
SOURCES = (
    ("Supplier Invoice for Payment", "make_payment_request_from_invoice"),
    ("Supplier Order", "make_payment_request_from_order"),
    ("Purchase Receipt", "make_payment_request_from_receipt"),
)
BASIS_MODULE = "hivefirm.money.doctype.payment_request.payment_request_basis"
LABEL = "Заявка на витрачання коштів"

MESSAGE_NOT_POSTED = "Документ-підстава не проведений"
MESSAGE_NOTHING_TO_PAY = "Немає залишку до оплати"
MESSAGE_EXISTING = "Для документа вже є заявки на суму {amount}"

# the requests that no longer claim money: rejected, cancelled, marked for deletion
CLOSED_STATES = ("rejected",)


def basis_entries() -> list[dict]:
    """Rows of the platform `BASIS`: a posted purchase document → a draft Payment Request."""
    return [
        {
            "source": source,
            "target": TARGET,
            "label": LABEL,
            "method": f"{BASIS_MODULE}.{method}",
            "args": {"source_name": "{name}"},
            "submitted": 1,
        }
        for source, method in SOURCES
    ]


def load_basis(doctype, name):
    """The posted basis document; an unposted one is rejected."""
    basis = frappe.get_doc(doctype, name)
    if basis.docstatus != 1:
        frappe.throw(MESSAGE_NOT_POSTED)
    return basis


def format_amount(value) -> str:
    """600.0 → «600,00»; the thousands are separated by a space."""
    return f"{frappe.utils.flt(value):,.2f}".replace(",", " ").replace(".", ",")


def open_requests_amount(basis_type, basis_name) -> float:
    """The sum of the requests already created for the document (not rejected, not cancelled, not deleted)."""
    rows = frappe.get_all(
        TARGET,
        filters={
            "basis_document_type": basis_type,
            "basis_document": basis_name,
            "docstatus": ["!=", 2],
            "deletion_mark": 0,
            "approval_state": ["not in", CLOSED_STATES],
        },
        pluck="document_amount",
    )
    return sum(frappe.utils.flt(value) for value in rows)


def warn_existing_requests(basis_type, basis_name):
    """A second request for the same document is allowed; the warning does not block."""
    existing = open_requests_amount(basis_type, basis_name)
    if existing > 0:
        frappe.msgprint(MESSAGE_EXISTING.format(amount=format_amount(existing)), alert=True)


def build_request(basis_type, basis, amount, payment_date):
    """A draft Payment Request filled from the basis; the remainder and the date are calculated by the caller.

    Currency is the currency of the basis; the form of payment is the default of the document («Безготівкові», the
    contract does not keep the main form of payment) with the main bank account of the organization.
    """
    from hivefirm.money.doctype.cash_payment.cash_payment_form import get_rate, main_bank_account
    from hivefirm.money.doctype.payment_request.payment_request_form import (
        _calculate_basis_purpose,
        _default_cash_flow_item,
        _user_employee,
    )

    amount = frappe.utils.flt(amount, 2)
    if amount <= 0:
        frappe.throw(MESSAGE_NOTHING_TO_PAY)

    today = frappe.utils.nowdate()
    doc = frappe.new_doc(TARGET)
    doc.organization = basis.organization
    doc.counterparty = basis.counterparty
    doc.contract = basis.contract
    doc.basis_document_type = basis_type
    doc.basis_document = basis.name
    doc.requester = _user_employee()
    doc.approval_state = "draft"
    doc.paid_amount = 0
    doc.posting_date = today
    doc.posting_time = frappe.utils.nowtime()
    doc.cash_kind = "bank"
    doc.bank_account = main_bank_account(basis.organization)
    doc.currency = basis.currency
    found = get_rate(doc.currency, today)
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found
    doc.cash_flow_item = _default_cash_flow_item()
    doc.document_amount = amount
    doc.payment_date = str(payment_date)[:10]
    doc.payment_purpose = _calculate_basis_purpose(basis_type, basis)
    warn_existing_requests(basis_type, basis.name)
    return doc


# ---------------------------------------------------------------- GRO-133: Cash Payment on the basis of other documents
# Source: docs/гроші/видаток-з-каси.md («Введення на підставі», «Цей створюється на підставі»).
# The Payroll Statement → Cash Payment entry («Видаток з каси», kind «Виплата зарплати») is registered by
# hivefirm.payroll (make_payout), so it is not registered again here: a second entry would give two buttons.

CASH_TARGET = "Cash Payment"
CASH_LABEL = "Видаток з каси"
CASH_MODULE = "hivefirm.money.basis"
CASH_SOURCES = (
    ("Supplier Invoice for Payment", "make_cash_payment_from_invoice", {"submitted": 1}),
    ("Supplier Order", "make_cash_payment_from_order", {"submitted": 1}),
    ("Purchase Receipt", "make_cash_payment_from_receipt", {"submitted": 1}),
    ("Payment Request", "make_cash_payment_from_request", {"when": {"approval_state": "approved"}}),
    ("Customer Return", "make_cash_payment_from_customer_return", {"submitted": 1}),
    ("Cash Receipt", "make_cash_payment_from_cash_receipt", {"submitted": 1, "when": {"operation_kind": "customer_payment"}}),
)


def cash_payment_basis_entries() -> list[dict]:
    """Rows of the platform `BASIS`: six documents → a draft Cash Payment."""
    entries = []
    for source, method, extra in CASH_SOURCES:
        entries.append(
            {
                "source": source,
                "target": CASH_TARGET,
                "label": CASH_LABEL,
                "method": f"{CASH_MODULE}.{method}",
                "args": {"source_name": "{name}"},
                **extra,
            }
        )
    return entries


def _basis_text(basis_type, basis) -> str:
    from hivefirm.money.doctype.payment_request.payment_request_form import _calculate_basis_purpose

    return _calculate_basis_purpose(basis_type, basis)


def _counterparty_name(counterparty) -> str:
    return (frappe.db.get_value("Counterparty", counterparty, "counterparty_name") or counterparty) if counterparty else ""


def _new_cash_payment(kind, organization, currency):
    """A draft Cash Payment with the defaults of the creation: the main box of the organization, its currency and cashier,
    the rate (А1) and the cash flow item (А4); the identity document, attachment and comment stay empty."""
    from hivefirm.money.doctype.cash_payment import cash_payment_form as cash

    doc = frappe.new_doc(CASH_TARGET)
    doc.operation_kind = kind
    doc.organization = organization
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.cash_box = cash.main_cash_box(organization)
    values = frappe.db.get_value("Cash Box", doc.cash_box, ["currency", "cashier"], as_dict=True) if doc.cash_box else None
    doc.currency = (values.currency if values else None) or currency
    doc.cashier = values.cashier if values else None
    cash._apply_rate(doc)
    doc.cash_flow_item = cash.default_cash_flow_item(kind)
    doc.document_amount = 0
    return doc


def _finish_cash_payment(doc, amount, issued_to, basis_text=None):
    """A zero remainder is refused; else the row, the total and the texts of the document are filled."""
    from hivefirm.money.doctype.cash_payment import cash_payment_form as cash

    amount = round(frappe.utils.flt(amount), 2)
    if amount <= 0:
        frappe.throw(MESSAGE_NOTHING_TO_PAY)
    doc.issued_to = issued_to
    doc.basis = basis_text
    row = doc.payment_details[0]
    row.payment_amount = amount
    cash._recalculate_rows(doc)
    cash.settlement_type_by_contract(row)
    cash.calculate_totals(doc)
    return doc


def _cash_supplier_payment(basis_type, basis, amount, row_columns):
    doc = _new_cash_payment("supplier_payment", basis.organization, basis.currency)
    doc.counterparty = basis.counterparty
    doc.append("payment_details", {"contract": basis.contract, **row_columns})
    return _finish_cash_payment(doc, amount, _counterparty_name(basis.counterparty), _basis_text(basis_type, basis)[:250])


@frappe.whitelist()
def make_cash_payment_from_invoice(source_name):
    from hivefirm.money.doctype.payment_request.payment_request_basis import INVOICE, _invoice_remainder

    invoice = load_basis(INVOICE, source_name)
    return _cash_supplier_payment(INVOICE, invoice, _invoice_remainder(invoice), {"invoice_type": INVOICE, "invoice": invoice.name})


@frappe.whitelist()
def make_cash_payment_from_order(source_name):
    from hivefirm.money.doctype.payment_request.payment_request_basis import ORDER, _order_rows

    order = load_basis(ORDER, source_name)
    remainder = sum((frappe.utils.flt(row["amount_currency"]) for row in _order_rows(order)), 0.0)
    return _cash_supplier_payment(ORDER, order, remainder, {"order_type": ORDER, "order": order.name})


@frappe.whitelist()
def make_cash_payment_from_receipt(source_name):
    from hivefirm.money.doctype.payment_request.payment_request_basis import RECEIPT, _receipt_debt

    receipt = load_basis(RECEIPT, source_name)
    return _cash_supplier_payment(
        RECEIPT,
        receipt,
        _receipt_debt(receipt),
        {"settlement_document_type": RECEIPT, "settlement_document": receipt.name, "settlement_type": "debt"},
    )


@frappe.whitelist()
def make_cash_payment_from_request(source_name):
    """The counterparty, the contract and the balance of the request; the request goes to the row."""
    from hivefirm.money.doctype.cash_payment.cash_payment_form import OPEN_APPROVAL_STATE, payment_request_balance

    request = frappe.get_doc("Payment Request", source_name)
    if request.get("approval_state") != OPEN_APPROVAL_STATE:
        frappe.throw(f"Заявка „{request.name}“ не погоджена")
    doc = _new_cash_payment("supplier_payment", request.organization, request.currency)
    doc.counterparty = request.counterparty
    doc.append("payment_details", {"contract": request.contract, "payment_request": request.name})
    return _finish_cash_payment(
        doc, payment_request_balance(request.name), _counterparty_name(request.counterparty), request.get("payment_purpose")
    )


def _cash_customer_refund(organization, currency, counterparty, contract, amount, basis_text=None):
    doc = _new_cash_payment("customer_refund", organization, currency)
    doc.counterparty = counterparty
    doc.append("payment_details", {"contract": contract})
    return _finish_cash_payment(doc, amount, _counterparty_name(counterparty), basis_text)


@frappe.whitelist()
def make_cash_payment_from_customer_return(source_name):
    ret = load_basis("Customer Return", source_name)
    return _cash_customer_refund(
        ret.organization, ret.currency, ret.counterparty, ret.contract, ret.document_amount, _basis_text("Customer Return", ret)
    )


@frappe.whitelist()
def make_cash_payment_from_cash_receipt(source_name):
    """A receipt of the kind «Оплата від покупця» → the refund to the same counterparty, contract and amount."""
    receipt = load_basis("Cash Receipt", source_name)
    if receipt.get("operation_kind") != "customer_payment":
        frappe.throw("Введення на підставі доступне лише для виду «Оплата від покупця»")
    rows = receipt.get("payment_details") or []
    contract = rows[0].get("contract") if rows else None
    return _cash_customer_refund(
        receipt.organization, receipt.currency, receipt.counterparty, contract, receipt.document_amount
    )
