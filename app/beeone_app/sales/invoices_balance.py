# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Invoices for Payment Register: the one place that reads «to pay», «% paid», «Overpayment» and unpaid invoices (PRD-156).

Source of truth: docs/продажі/регістр-рахунки-на-оплату.md (sections «Призначення», «Контроль», «Типові запити»).
`amount` is signed and in the invoice currency: the posted invoice is a receipt (positive, `document_amount`),
a payment (cash receipt, bank receipt, card operation) is an expense (negative).
The register has no `control_negative`: a negative balance is an overpayment and never blocks posting a payment.
The customer order does not write the register, so every function takes an invoice only.
"""

import frappe
from frappe import _
from frappe.utils import flt

REGISTER = "Invoices for Payment Register"
INVOICE = "Sales Invoice for Payment"
PRECISION = 2


def _name(invoice) -> str:
    return invoice if isinstance(invoice, str) else invoice.name


def _rows(invoice, fields=("amount",)) -> list:
    return frappe.get_all(
        REGISTER,
        filters={"invoice": _name(invoice)},
        fields=list(fields),
        limit_page_length=0,
    )


def balance(invoice) -> float:
    """Current balance of `amount` by the invoice (issued minus paid), in the invoice currency; negative is an overpayment."""
    return flt(sum(flt(row.get("amount")) for row in _rows(invoice)), PRECISION)


def _issued_and_paid(invoice) -> tuple[float, float]:
    issued = paid = 0.0
    for row in _rows(invoice):
        amount = flt(row.get("amount"))
        if amount > 0:
            issued += amount
        else:
            paid -= amount
    return flt(issued, PRECISION), flt(paid, PRECISION)


def paid_amount(invoice) -> float:
    """Sum of the expenses (payments) by the invoice."""
    return _issued_and_paid(invoice)[1]


def paid_percent(invoice) -> float:
    """Paid / issued × 100, rounded to 0.1; 0 for an invoice of zero amount."""
    issued, paid = _issued_and_paid(invoice)
    if not issued:
        return 0.0
    return flt(paid / issued * 100, 1)


def status_label(invoice) -> str:
    """«Переплата» when the balance is negative, «Оплачено» when it is zero and the invoice is posted,
    «Не оплачено» when nothing is paid, otherwise «Частково оплачено»."""
    rest = balance(invoice)
    if rest < 0:
        return _("Переплата")
    if rest == 0 and frappe.db.get_value(INVOICE, _name(invoice), "docstatus") == 1:
        return _("Оплачено")
    if not paid_amount(invoice):
        return _("Не оплачено")
    return _("Частково оплачено")


def unpaid_invoices(organization, on_date) -> list[dict]:
    """Invoices of the organization with a balance above 0 on the date: `invoice`, `counterparty`, `currency`, `balance`, `due_date`.

    Currencies are kept apart: the key of a row is (invoice, counterparty, currency).
    """
    rows = frappe.get_all(
        REGISTER,
        filters={"organization": organization, "posting_date": ["<=", on_date]},
        fields=["invoice", "counterparty", "currency", "amount", "due_date"],
        limit_page_length=0,
    )
    totals: dict = {}
    for row in rows:
        key = (row.get("invoice"), row.get("counterparty"), row.get("currency"))
        entry = totals.setdefault(key, {"balance": 0.0, "due_date": None})
        entry["balance"] += flt(row.get("amount"))
        entry["due_date"] = entry["due_date"] or row.get("due_date")

    open_keys = {key: entry for key, entry in totals.items() if flt(entry["balance"], PRECISION) > 0}
    if not open_keys:
        return []
    posted = set(
        frappe.get_all(
            INVOICE,
            filters={"name": ["in", sorted({key[0] for key in open_keys})], "docstatus": 1},
            pluck="name",
            limit_page_length=0,
        )
    )
    return [
        {
            "invoice": invoice,
            "counterparty": counterparty,
            "currency": currency,
            "balance": flt(entry["balance"], PRECISION),
            "due_date": entry["due_date"],
        }
        for (invoice, counterparty, currency), entry in open_keys.items()
        if invoice in posted
    ]


def payments_total(date_from, date_to, organization=None) -> float:
    """Sum of the payments (expenses of the register) for the period, optionally of one organization."""
    filters = {"direction": "expense", "posting_date": ["between", [date_from, date_to]]}
    if organization:
        filters["organization"] = organization
    rows = frappe.get_all(REGISTER, filters=filters, fields=["amount"], limit_page_length=0)
    return flt(sum(abs(flt(row.get("amount"))) for row in rows), PRECISION)
