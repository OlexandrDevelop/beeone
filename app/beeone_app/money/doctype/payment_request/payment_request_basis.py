# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Request: create on the basis of a Supplier Invoice for Payment, a Supplier Order, a Purchase Receipt (GRO-237).

Source of truth: docs/гроші/заявка-на-витрачання-коштів.md (section «Введення на підставі»). The amount is the remainder
to pay: the invoice — by the register of the invoices (amount minus the posted payments); the order — by the plan of the
payments of the order (Payment Calendar); the receipt — the debt by the receipt (Supplier Settlements). The shared part
(the checks, the defaults, the warning of the earlier requests) is in beeone_app/money/basis.py.
"""

from decimal import Decimal

import frappe

from beeone_app.money.basis import build_request, load_basis

INVOICE = "Supplier Invoice for Payment"
ORDER = "Supplier Order"
RECEIPT = "Purchase Receipt"


def _d(value):
    return Decimal(str(value or 0))


def _invoice_remainder(invoice) -> float:
    """The amount of the invoice minus the posted payments by it."""
    rows = frappe.get_all(
        "Invoices for Payment Register", filters={"invoice": invoice.name}, pluck="amount"
    )
    if rows:
        return float(sum((_d(value) for value in rows), Decimal(0)))
    paid = Decimal(0)
    for detail in ("Cash Payment Detail", "Bank Payment Detail"):
        paid += sum(
            (
                _d(value)
                for value in frappe.get_all(
                    detail,
                    filters={"invoice_type": INVOICE, "invoice": invoice.name, "docstatus": 1},
                    pluck="payment_amount",
                )
            ),
            Decimal(0),
        )
    return float(_d(invoice.document_amount) - paid)


def _later_of_today(date) -> str:
    today = frappe.utils.nowdate()
    if not date:
        return today
    return max(str(frappe.utils.getdate(date)), today)


def _order_rows(order):
    """The remainder of the plan of the order by dates (Payment Calendar), in the currency of the order."""
    from beeone_app.money.calendar import calendar_plan_balance

    return [
        row
        for row in calendar_plan_balance(order.organization, order.name)
        if row["direction"] == "payment" and row["currency"] == order.currency
    ]


def _receipt_debt(receipt) -> float:
    """The debt by the receipt: receipts minus expenses of «Борг» whose settlement document is the receipt. A contract
    settled «За договором» keeps its debt without the documents: the debt of the contract, not above the receipt."""
    if receipt.get("contract") and frappe.db.get_value("Counterparty Contract", receipt.contract, "settlement_mode") == "by_contract":
        rows = frappe.get_all(
            "Supplier Settlements",
            filters={"contract": receipt.contract, "settlement_type": "debt"},
            fields=["amount_currency"],
        )
        debt = sum((_d(r.amount_currency) for r in rows), Decimal(0))
        return float(max(min(debt, _d(receipt.get("document_amount"))), Decimal(0)))
    rows = frappe.get_all(
        "Supplier Settlements",
        filters={
            "settlement_document_type": RECEIPT,
            "settlement_document": receipt.name,
            "settlement_type": "debt",
        },
        fields=["amount_currency"],
    )
    return float(sum((_d(r.amount_currency) for r in rows), Decimal(0)))


@frappe.whitelist()
def make_payment_request_from_invoice(source_name):
    invoice = load_basis(INVOICE, source_name)
    # «Оплатити до», but not earlier than today
    return build_request(INVOICE, invoice, _invoice_remainder(invoice), _later_of_today(invoice.get("due_date")))


@frappe.whitelist()
def make_payment_request_from_order(source_name):
    order = load_basis(ORDER, source_name)
    rows = _order_rows(order)
    remainder = sum((_d(row["amount_currency"]) for row in rows), Decimal(0))
    # the nearest date of the plan that still has a remainder
    dates = [row["payment_date"] for row in rows if row["amount_currency"] > 0]
    return build_request(ORDER, order, float(remainder), dates[0] if dates else frappe.utils.nowdate())


@frappe.whitelist()
def make_payment_request_from_receipt(source_name):
    receipt = load_basis(RECEIPT, source_name)
    term = frappe.db.get_value("Counterparty Contract", receipt.contract, "payment_term_days")
    date = frappe.utils.add_days(receipt.posting_date, int(term or 0))
    return build_request(RECEIPT, receipt, _receipt_debt(receipt), date)


# ---------------------------------------------------------------- GRO-238: command «Створити платіж»
# Source: docs/гроші/заявка-на-витрачання-коштів.md («Введення на підставі», «Форми»). The documents are filled by the
# functions of GRO-133 (Cash Payment), GRO-171 (Bank Payment) and GRO-208 (Payment Order); here are the availability
# check and the choice of the document by the payment form of the request.

MESSAGE_NOT_APPROVED = "Заявка не погоджена"
MESSAGE_NO_BALANCE = "Немає залишку до оплати"
PAYMENT_TARGETS = {
    "Cash Payment": "beeone_app.money.basis.make_cash_payment_from_request",
    "Bank Payment": "beeone_app.money.doctype.bank_payment.bank_payment.make_from_payment_request",
    "Payment Order": "beeone_app.money.doctype.payment_order.payment_order_basis.make_from_payment_request",
}
KIND_TARGETS = {"cash": "Cash Payment", "bank": "Bank Payment"}


def check_payment_available(name):
    """«Заявка не погоджена» for a state other than approved, «Немає залишку до оплати» for a zero balance."""
    from beeone_app.money.doctype.payment_request.payment_request_paid import request_balance

    if frappe.db.get_value("Payment Request", name, "approval_state") != "approved":
        frappe.throw(MESSAGE_NOT_APPROVED)
    if request_balance(name) <= 0:
        frappe.throw(MESSAGE_NO_BALANCE)


@frappe.whitelist()
def create_payment(source_name, target=None):
    """A draft payment document of the request; without `target` it is chosen by the payment form (cash → Cash Payment,
    bank → Bank Payment). The request is not changed."""
    check_payment_available(source_name)
    if not target:
        target = KIND_TARGETS.get(frappe.db.get_value("Payment Request", source_name, "cash_kind"), "Bank Payment")
    if target not in PAYMENT_TARGETS:
        frappe.throw(f"Введення на підставі недоступне для {target}")
    return frappe.get_attr(PAYMENT_TARGETS[target])(source_name)
