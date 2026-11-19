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
