# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Statement: filling of the «Працівники» table (ZAR-080).

Source: docs/зарплата/платіжна-відомість.md (Алгоритми › А1, А2).
А1 fills by the debt of the register «Розрахунки з персоналом», А2 by `net_pay` of the basis accrual.
The rows are sorted by the full name of the employee."""

import json

import frappe

from beeone_app.payroll import settlements
from beeone_app.payroll.doctype.payroll_statement.payroll_statement_form import CARD, TABLE

CONFIRM_REFILL = "Перезаповнити список „Працівники“?"
UNPAID_STATES = ("approved", "partially_paid")
WARNING_METHOD = "Співробітник „{0}“ отримує зарплату іншим способом"


def _round(value):
    return round(float(value or 0), 2)


def _employee(employee):
    return frappe.db.get_value("Employee", employee, ["title", "payout_method", "iban"], as_dict=True) or frappe._dict()


def _included_in_other_statements(doc, employee):
    """Σ (amount − paid) of the employee in the other approved or partially paid statements of the same month."""
    rows = frappe.db.sql(
        """select coalesce(sum(row.amount - row.paid), 0) from `tabPayroll Statement Employee` row
        join `tabPayroll Statement` head on head.name = row.parent
        where row.employee = %(employee)s and head.organization = %(organization)s and head.pay_period = %(pay_period)s
        and head.state in %(states)s and head.name != %(name)s""",
        {
            "employee": employee,
            "organization": doc.organization,
            "pay_period": frappe.utils.get_first_day(doc.pay_period),
            "states": UNPAID_STATES,
            "name": doc.get("name") or "",
        },
    )
    return float(rows[0][0]) if rows else 0.0


def _paid_for_month(doc, employee):
    """Posted payouts of the month of accrual: the expense of the register «Розрахунки з персоналом»."""
    rows = frappe.db.sql(
        """select coalesce(-sum(amount), 0) from `tabPayroll Settlements`
        where organization = %(organization)s and employee = %(employee)s and pay_period = %(pay_period)s
        and direction = 'expense'""",
        {"organization": doc.organization, "employee": employee, "pay_period": frappe.utils.get_first_day(doc.pay_period)},
    )
    return float(rows[0][0]) if rows else 0.0


def _row(doc, employee, amount):
    values = _employee(employee)
    return {
        "employee": employee,
        "balance": _round(settlements.debt_for(employee, doc.pay_period, doc.get("posting_date") or frappe.utils.today(), doc.organization)),
        "amount": _round(amount),
        "iban": values.iban if doc.get("payout_method") == CARD else None,
        "paid": 0,
    }


def _store(doc, items):
    """Replaces the table with the items [(employee, amount)] sorted by the full name."""
    items = sorted(items, key=lambda item: ((_employee(item[0]).title or "").casefold(), item[0]))
    doc.set(TABLE, [])
    for employee, amount in items:
        doc.append(TABLE, _row(doc, employee, amount))


def fill_by_debt(doc):
    """А1: the employees of the organization (and the department) with the payout method of the statement."""
    if not (doc.get("organization") and doc.get("pay_period") and doc.get("payout_method")):
        doc.set(TABLE, [])
        return []
    filters = {"organization": doc.organization, "deletion_mark": 0, "payout_method": doc.payout_method}
    if doc.get("department"):
        filters["department"] = doc.department
    date = doc.get("posting_date") or frappe.utils.today()
    items = []
    for employee in frappe.get_all("Employee", filters=filters, pluck="name"):
        balance = float(settlements.debt_for(employee, doc.pay_period, date, doc.organization))
        if balance <= 0:
            continue
        amount = max(balance - _included_in_other_statements(doc, employee), 0.0)
        if amount > 0:
            items.append((employee, amount))
    _store(doc, items)
    return []


def fill_by_accrual(doc):
    """А2: the employees of the basis with net_pay > 0; the amount is net_pay less the payouts already made for the month.

    Returns the warnings about the employees with another payout method (they are added anyway, ZAR-083 checks them)."""
    if not doc.get("payroll_accrual"):
        return []
    totals = frappe.get_doc("Payroll Accrual", doc.payroll_accrual).get("employee_totals") or []
    items, warnings = {}, []
    for total in totals:
        net_pay = float(total.get("net_pay") or 0)
        if net_pay <= 0:
            continue
        amount = net_pay - _paid_for_month(doc, total.employee)
        if amount <= 0:
            continue
        items[total.employee] = items.get(total.employee, 0.0) + amount
    for employee in items:
        values = _employee(employee)
        if values.payout_method != doc.get("payout_method"):
            warnings.append(frappe._(WARNING_METHOD).format(values.title or employee))
    _store(doc, list(items.items()))
    return warnings


def _load(doc):
    doc = json.loads(doc) if isinstance(doc, str) else doc
    return frappe.get_doc(doc)


def _result(doc, warnings):
    return {"employees": [row.as_dict() for row in doc.get(TABLE)], "warnings": warnings}


@frappe.whitelist()
def fill_by_debt_command(doc):
    """Command «Заповнити за боргом» of the form."""
    doc = _load(doc)
    doc.check_permission("write")
    return _result(doc, fill_by_debt(doc))


@frappe.whitelist()
def fill_by_accrual_command(doc):
    """Command «Заповнити за нарахуванням» of the form."""
    doc = _load(doc)
    doc.check_permission("write")
    return _result(doc, fill_by_accrual(doc))
