# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: calculated statuses of the list — payment, overdue, invalid, balance, % paid (PRD-046).

Source of truth: docs/продажі/рахунок-на-оплату.md («Статуси», «Форми › Форма списку»), docs/продажі/регістр-рахунки-на-оплату.md.
There is no state catalog: the statuses are calculated from the register «Invoices for Payment Register» and never change
the availability of the fields. The colors of the statuses are in `beeone_app.sales.platform.STATUS_COLORS`.
"""

import frappe
from frappe.utils import cint, flt, getdate, today

REGISTER = "Invoices for Payment Register"
INVOICE = "Sales Invoice for Payment"
PRECISION = 2

UNPOSTED = "Не проведено"
NOT_PAID = "Не оплачений"
PARTIAL = "Частково оплачений"
PAID = "Оплачений"
OVERDUE = "Прострочений"
INVALID = "Недійсний"
OVERPAID = "Переплата"


def _load(invoice_names, on_date=None) -> dict:
    """`{name: {amount, balance, paid, percent}}` for the invoices; two queries for any number of them.

    `balance` is the register balance by the invoice (on `on_date` when given); an invoice that is not posted has
    `balance == amount`. `paid = amount - balance` (negative for a cancelled invoice); `percent` is `paid / amount`
    rounded to a whole number within 0…100 (0 for a zero amount).
    """
    names = list(dict.fromkeys(invoice_names or []))
    if not names:
        return {}
    invoices = frappe.get_all(
        INVOICE,
        filters={"name": ["in", names]},
        fields=["name", "docstatus", "document_amount", "due_date", "valid_until"],
        limit_page_length=0,
    )
    filters = {"invoice": ["in", names]}
    if on_date:
        filters["posting_date"] = ["<=", on_date]
    balances: dict = {}
    for row in frappe.get_all(REGISTER, filters=filters, fields=["invoice", "amount"], limit_page_length=0):
        balances[row.invoice] = balances.get(row.invoice, 0.0) + flt(row.amount)

    result = {}
    for invoice in invoices:
        amount = flt(invoice.document_amount, PRECISION)
        balance = flt(balances.get(invoice.name, 0.0), PRECISION) if cint(invoice.docstatus) == 1 else amount
        paid = flt(amount - balance, PRECISION)
        percent = min(max(round(paid / amount * 100), 0), 100) if amount else 0
        result[invoice.name] = {
            "amount": amount,
            "balance": balance,
            "paid": paid,
            "percent": percent,
            "docstatus": cint(invoice.docstatus),
            "due_date": invoice.due_date,
            "valid_until": invoice.valid_until,
        }
    return result


def payment_info(invoice_names, on_date=None) -> dict:
    """`{name: {amount, balance, paid, percent}}` — see `_load`; two queries for any number of invoices."""
    keys = ("amount", "balance", "paid", "percent")
    return {name: {key: values[key] for key in keys} for name, values in _load(invoice_names, on_date).items()}


def payment_status(doc_info) -> str:
    """Payment status from `docstatus`, `amount` and `balance` of `doc_info` (a dict or a document)."""
    if cint(doc_info.get("docstatus")) == 0:
        return UNPOSTED
    amount = flt(doc_info.get("amount"), PRECISION)
    balance = flt(doc_info.get("balance"), PRECISION)
    if balance <= 0:
        return PAID
    if balance == amount:
        return NOT_PAID
    return PARTIAL


def is_overdue(doc_info, on_date=None) -> bool:
    """Balance above 0 and the due date is before today (the due date itself is not overdue)."""
    due_date = doc_info.get("due_date")
    if cint(doc_info.get("docstatus")) != 1 or not due_date or flt(doc_info.get("balance"), PRECISION) <= 0:
        return False
    return getdate(due_date) < getdate(on_date or today())


def is_invalid(doc_info, on_date=None) -> bool:
    """`valid_until` is filled and before today."""
    valid_until = doc_info.get("valid_until")
    return bool(valid_until) and getdate(valid_until) < getdate(on_date or today())


def status_labels(doc_info, on_date=None) -> list:
    """The labels of the list: the payment status («Прострочений» replaces «Не оплачений»/«Частково оплачений»),
    then «Переплата» for a negative balance and «Недійсний» as extra labels beside it."""
    status = payment_status(doc_info)
    labels = [OVERDUE if status in (NOT_PAID, PARTIAL) and is_overdue(doc_info, on_date) else status]
    if status != UNPOSTED and flt(doc_info.get("balance"), PRECISION) < 0:
        labels.append(OVERPAID)
    if is_invalid(doc_info, on_date):
        labels.append(INVALID)
    return labels


def list_statuses(invoice_names, on_date=None) -> dict:
    """`{name: {amount, balance, paid, percent, status, labels, overdue, invalid}}` for the list columns and filters."""
    result = {}
    for name, values in _load(invoice_names, on_date).items():
        labels = status_labels(values, on_date)
        result[name] = {
            **{key: values[key] for key in ("amount", "balance", "paid", "percent")},
            "status": labels[0],
            "labels": labels,
            "overdue": labels[0] == OVERDUE,
            "invalid": INVALID in labels,
        }
    return result
