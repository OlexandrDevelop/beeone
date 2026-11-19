# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Request: create on the basis of a Supplier Invoice for Payment, a Supplier Order, a Purchase Receipt (GRO-237).

Source of truth: docs/гроші/заявка-на-витрачання-коштів.md (section «Введення на підставі»). The amount is the remainder
to pay: the invoice — by the register of the invoices (amount minus the posted payments); the order — by the plan of the
payments of the order (Payment Calendar); the receipt — the debt by the receipt (Supplier Settlements). The shared part
(the checks, the defaults, the warning of the earlier requests) is in hivefirm/money/basis.py.
"""

from decimal import Decimal

import frappe

from hivefirm.money.basis import build_request, load_basis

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
    from hivefirm.money.calendar import calendar_plan_balance

    return [
        row
        for row in calendar_plan_balance(order.organization, order.name)
        if row["direction"] == "payment" and row["currency"] == order.currency
    ]


def _receipt_debt(receipt) -> float:
    """The debt by the receipt: receipts minus expenses of «Борг» whose settlement document is the receipt."""
    rows = frappe.get_all(
        "Supplier Settlements",
        filters={
            "settlement_document_type": RECEIPT,
            "settlement_document": receipt.name,
            "settlement_type": "debt",
        },
        fields=["amount_currency", "direction"],
    )
    return float(sum((_d(r.amount_currency) * (1 if r.direction == "receipt" else -1) for r in rows), Decimal(0)))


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
