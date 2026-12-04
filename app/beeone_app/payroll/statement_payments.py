# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Statement: payouts, «Виплачено» and the rows for the money documents (ZAR-082).

Source: docs/зарплата/платіжна-відомість.md (Підсумки документа; Ідентифікатор документа та структура рядків для
інших документів; Рухи по регістрах). The statement writes no registers: `paid` of a row is the sum of the expense
of «Розрахунки з персоналом» written by posted payouts (Cash Payment / Bank Payment, kind «Виплата зарплати») that
refer to the statement. The money documents only read the rows and write the movements.
"""

import frappe
from frappe import _
from frappe.utils import flt, formatdate

DOCTYPE = "Payroll Statement"
PAYOUT_DOCTYPES = ("Cash Payment", "Bank Payment")
PAYOUT_KIND = "payroll"
ELIGIBLE_STATES = ("approved", "partially_paid")
# the payout method of the statement that a money document pays
METHOD_BY_DOCTYPE = {"Cash Payment": "cash", "Bank Payment": "card", "Payment Order": "card"}
EXCESS_MESSAGE = "Сума платежу перевищує залишок відомості ({0})"


def _money(value):
    return f"{flt(value, 2):,.2f}".replace(",", " ").replace(".", ",")


def statement_title(name):
    """«Платіжна відомість № {name} від {дата}»: the way the statement is shown in the money documents."""
    posting_date = frappe.db.get_value(DOCTYPE, name, "posting_date")
    return f"Платіжна відомість № {name} від {formatdate(posting_date, 'dd.mm.yyyy')}"


def eligible_statements(organization, payout_method=None, doctype=None):
    """Names of the statements a money document may choose: approved or partially paid, of the organization,
    with the payout method of the document and a remainder to pay above zero («проведена» = «затверджена»)."""
    method = METHOD_BY_DOCTYPE.get(doctype) if doctype else None
    method = method or payout_method
    filters = {"organization": organization, "state": ["in", list(ELIGIBLE_STATES)], "statement_kind": ["!=", "contributions"]}
    if method:
        filters["payout_method"] = method
    rows = frappe.get_all(
        DOCTYPE, filters=filters, fields=["name", "total_amount", "paid_amount"], order_by="posting_date asc, name asc", limit_page_length=0
    )
    return [r.name for r in rows if payout_rows(r.name)]


def payout_rows(name, exclude=None):
    """The rows for the money documents: (employee, amount − paid, iban) with the remainder above zero, in row order."""
    doc = frappe.get_doc(DOCTYPE, name)
    from beeone_app.payroll.deposits import deposited_by_employee

    deposited = deposited_by_employee(name)
    paid = paid_by_employee(name, exclude=exclude)
    result = []
    for row in doc.get("employees") or []:
        rest = round(flt(row.amount) - flt(paid.get(row.employee)) - flt(deposited.get(row.employee)), 2)
        if rest > 0:
            result.append({"employee": row.employee, "amount": rest, "iban": row.iban})
    return result


def distribute(name, payment_amount, exclude=None, employee=None):
    """Spreads the payment over the rows in row order, not above the remainder of a row; rows with zero are not returned."""
    rows = payout_rows(name, exclude=exclude)
    # A bank credit is for the named recipient, never the first unpaid employee.
    if employee:
        rows = [row for row in rows if row['employee'] == employee]
    remainder = round(sum(r["amount"] for r in rows), 2)
    rest = round(flt(payment_amount), 2)
    if rest > remainder:
        frappe.throw(_(EXCESS_MESSAGE).format(_money(remainder)), frappe.ValidationError)
    result = []
    for row in rows:
        if rest <= 0:
            break
        share = round(min(rest, row["amount"]), 2)
        rest = round(rest - share, 2)
        result.append({"employee": row["employee"], "amount": share})
    return result


def paid_by_employee(name, exclude=None):
    """{employee: Σ expense of «Розрахунки з персоналом»} written by the posted payouts of the statement."""
    if frappe.db.get_value(DOCTYPE, name, 'statement_kind') == 'deposited':
        from beeone_app.payroll.deposits import paid_by_employee as deposited_paid

        return deposited_paid(name, exclude=exclude)
    pay_period = frappe.db.get_value(DOCTYPE, name, "pay_period")
    paid = {}
    for doctype in PAYOUT_DOCTYPES:
        if not frappe.get_meta(doctype).has_field("payroll_sheet"):
            continue
        payouts = frappe.get_all(
            doctype, filters={"docstatus": 1, "operation_kind": PAYOUT_KIND, "payroll_sheet": name}, pluck="name", limit_page_length=0
        )
        if exclude and doctype == exclude[0]:
            payouts = [p for p in payouts if p != exclude[1]]
        if not payouts:
            continue
        rows = frappe.get_all(
            "Payroll Settlements",
            filters={
                "registrar_type": doctype,
                "registrar": ["in", payouts],
                "direction": "expense",
                "pay_period": pay_period,
            },
            fields=["employee", "amount"],
            limit_page_length=0,
        )
        for r in rows:
            paid[r.employee] = round(paid.get(r.employee, 0) - flt(r.amount), 2)
    return paid


def refresh_statement(name):
    """Recalculates `paid` of the rows, `paid_amount` and `state` of the statement; called after posting and cancelling a payout."""
    if not name or not frappe.db.exists(DOCTYPE, name):
        return
    from beeone_app.payroll.doctype.payroll_statement.payroll_statement_form import recalculate_state

    doc = frappe.get_doc(DOCTYPE, name)
    paid = paid_by_employee(name)
    for row in doc.get("employees") or []:
        row.paid = paid.get(row.employee, 0)
        frappe.db.set_value("Payroll Statement Employee", row.name, "paid", row.paid, update_modified=False)
    doc.paid_amount = round(sum(flt(r.paid) for r in doc.get("employees") or []), 2)
    recalculate_state(doc)
    frappe.db.set_value(DOCTYPE, name, {"paid_amount": doc.paid_amount, "state": doc.state}, update_modified=False)


def on_payout_change(doc, method=None):
    """Document event of Cash Payment / Bank Payment (on_submit, on_cancel)."""
    if doc.get("operation_kind") == PAYOUT_KIND and doc.get("payroll_sheet"):
        refresh_statement(doc.payroll_sheet)
