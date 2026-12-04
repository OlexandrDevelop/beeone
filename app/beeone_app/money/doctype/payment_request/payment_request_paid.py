# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Request: paid amount by the request (A1) and the automatic state «Оплачено» (GRO-236).

Source: docs/гроші/заявка-на-витрачання-коштів.md (Підсумки документа; Алгоритми А1; Поведінка полів › Оплачено;
Статуси), docs/гроші/надходження-в-касу.md#алгоритми (А2).
"""

import frappe
from frappe.utils import flt

DOCTYPE = "Payment Request"
# payment document -> its table with the column «Заявка» (GRO-133, GRO-163)
PAYMENT_TABLES = {
    "Cash Payment": "Cash Payment Detail",
    "Bank Payment": "Bank Payment Detail",
}


def _rate(rate, multiplicity):
    return flt(rate) or 1.0, int(multiplicity or 1) or 1


def _in_request_currency(row, payment, request):
    """The row amount in the currency of the request (A2 of the cash receipt)."""
    amount = flt(row.payment_amount)
    if not payment.currency or payment.currency == request.currency:
        return amount
    contract_currency = frappe.db.get_value("Counterparty Contract", row.contract, "settlement_currency")
    if contract_currency and contract_currency == request.currency and flt(row.settlement_amount):
        return flt(row.settlement_amount)  # already counted at the payment rate in the contract currency
    pay_rate, pay_mult = _rate(payment.exchange_rate, payment.exchange_multiplicity)
    req_rate, req_mult = _rate(request.exchange_rate, request.exchange_multiplicity)
    return amount * pay_rate / pay_mult * req_mult / req_rate


def recalc_paid(request_name):
    """A1: paid_amount = Σ payment_amount of the rows of posted Cash Payment / Bank Payment with the request."""
    request = frappe.db.get_value(
        DOCTYPE, request_name, ["currency", "exchange_rate", "exchange_multiplicity", "document_amount", "approval_state"],
        as_dict=True,
    )
    if not request:
        return 0.0
    paid = 0.0
    for parent_type, child_type in PAYMENT_TABLES.items():
        rows = frappe.get_all(
            child_type,
            filters={"payment_request": request_name, "parenttype": parent_type},
            fields=["parent", "contract", "payment_amount", "settlement_amount"],
        )
        payments = {}
        for row in rows:
            if row.parent not in payments:
                payments[row.parent] = frappe.db.get_value(
                    parent_type, row.parent, ["docstatus", "currency", "exchange_rate", "exchange_multiplicity"], as_dict=True
                )
            payment = payments[row.parent]
            if payment and payment.docstatus == 1:
                paid += _in_request_currency(row, payment, request)
    paid = flt(paid, 2)
    frappe.db.set_value(DOCTYPE, request_name, "paid_amount", paid, update_modified=False)
    _move_state(request_name, request.approval_state, paid, flt(request.document_amount))
    return paid


def _move_state(request_name, state, paid, amount):
    """«Погоджено» → «Оплачено» when paid in full, back when the payment is cancelled; other states stay."""
    from beeone_app.money.doctype.payment_request.payment_request import set_state_system

    if state == "approved" and paid >= amount:
        set_state_system(request_name, "paid")
    elif state == "paid" and paid < amount:
        set_state_system(request_name, "approved")


def request_balance(request_name):
    """The balance of the request: document_amount − paid_amount."""
    amount, paid = frappe.db.get_value(DOCTYPE, request_name, ["document_amount", "paid_amount"]) or (0, 0)
    return flt(flt(amount) - flt(paid), 2)


def _requests(doc):
    return {row.get("payment_request") for row in doc.get("payment_details") or [] if row.get("payment_request")}


def recalc_for_document(doc, event=None):
    """Hook of the payment documents: on_submit, on_cancel, on_update_after_submit."""
    names = _requests(doc)
    before = doc.get_doc_before_save() if event == "on_update_after_submit" else None
    if before:  # the requests that were in the rows before the edit in place
        names |= _requests(before)
    for name in sorted(names):
        recalc_paid(name)


def on_submit(doc, method=None):
    recalc_for_document(doc, "on_submit")


def on_cancel(doc, method=None):
    recalc_for_document(doc, "on_cancel")


def on_update_after_submit(doc, method=None):
    recalc_for_document(doc, "on_update_after_submit")
