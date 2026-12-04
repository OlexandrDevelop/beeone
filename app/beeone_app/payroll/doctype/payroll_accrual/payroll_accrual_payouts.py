# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Accrual: side effects and the ban on cancelling when payouts exist (ZAR-072).

Source: docs/зарплата/нарахування-зарплати.md (Побічні дії; Скасування проведення і повторне проведення).
Piecework orders of the piecework rows become «Оплачено» on posting and return to «Виконано» on cancelling;
hourly time records are not touched. Cancelling, reposting and editing in place are refused while a posted payout
exists for the debt of the document.
"""

import json

import frappe
from frappe import _

from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import month_start

ORDER = "Piecework Order"
PAYOUT_DOCTYPES = ("Cash Payment", "Bank Payment")
PAYOUT_MESSAGE = "За документом проведено виплату ({0}); скасуйте її"


def _loads(value):
    try:
        return list(json.loads(value)) if value else []
    except (TypeError, ValueError):
        return []


def _payout_meta(doctype):
    return frappe.get_meta(doctype)


def first_payout(doc):
    """Name of the first posted payout of the debt of the document, or None.

    A payout belongs to the debt when its payroll sheet refers to the document, or when it is any posted payout of the
    employees of the document for the month of the document (rows of «Розрахунки з персоналом» of the payout)."""
    found = []
    sheets = frappe.get_all("Payroll Statement", filters={"payroll_accrual": doc.name}, pluck="name") if doc.name else []
    for doctype in PAYOUT_DOCTYPES:
        if sheets and _payout_meta(doctype).has_field("payroll_sheet"):
            found += frappe.get_all(
                doctype,
                filters={"docstatus": 1, "operation_kind": "payroll", "payroll_sheet": ["in", sheets]},
                fields=["name", "posting_date", "posting_time"],
                limit_page_length=0,
            )
    employees = list(dict.fromkeys(r.employee for r in doc.get("accruals") or [] if r.get("employee")))
    if employees and doc.pay_period:
        settlements = frappe.get_all(
            "Payroll Settlements",
            filters={
                "organization": doc.organization,
                "employee": ["in", employees],
                "pay_period": month_start(doc.pay_period),
                "direction": "expense",
                "registrar_type": ["in", list(PAYOUT_DOCTYPES)],
            },
            fields=["registrar_type", "registrar"],
            limit_page_length=0,
        )
        for item in settlements:
            found += frappe.get_all(
                item.registrar_type,
                filters={"name": item.registrar, "docstatus": 1},
                fields=["name", "posting_date", "posting_time"],
                limit_page_length=0,
            )
    if not found:
        return None
    return min(found, key=lambda d: (str(d.posting_date), str(d.posting_time or ""), d.name)).name


def check_no_payouts(doc):
    name = first_payout(doc)
    if name:
        frappe.throw(_(PAYOUT_MESSAGE).format(name), frappe.ValidationError)


def _piecework_orders(doc):
    """Posted «Виконано» piecework orders of the piecework rows of the document, by their employees and production orders."""
    from beeone_app.payroll.calc.piecework import piecework_groups

    pairs = {}
    for row in doc.get("accruals") or []:
        if not row.get("employee") or not row.get("earning_kind"):
            continue
        if frappe.db.get_value("Earning Deduction Kind", row.earning_kind, "calc_method") != "piecework":
            continue
        pairs.setdefault(row.employee, set()).add(row.get("production_order") or None)
    orders = []
    for employee, production_orders in pairs.items():
        for group in piecework_groups(employee, doc.pay_period, doc.organization):
            if group["production_order"] in production_orders:
                orders += [name for name in group["orders"] if name not in orders]
    return orders


def _set_state(orders, state):
    for name in orders:
        if frappe.db.exists(ORDER, name):
            frappe.db.set_value(ORDER, name, "state", state, update_modified=False)


def mark_orders_paid(doc):
    orders = _piecework_orders(doc)
    _set_state(orders, "paid")
    doc.db_set("paid_orders", json.dumps(orders), update_modified=False)
    doc.paid_orders = json.dumps(orders)


def release_orders(doc):
    """Returns the orders recorded at posting to «Виконано»."""
    _set_state(_loads(doc.get("paid_orders")), "done")
    doc.db_set("paid_orders", None, update_modified=False)
    doc.paid_orders = None


def check_edit_allowed(doc):
    """Cancelling and editing in place are refused while payouts exist (no bypass)."""
    check_no_payouts(doc)
