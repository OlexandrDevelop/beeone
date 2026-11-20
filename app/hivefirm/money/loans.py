"""Loan balances: principal (A2) and interest (A3), in the loan currency."""

import frappe
from frappe.utils import add_days, flt, getdate


def _drawn(loan, on_date):
    return flt(frappe.db.sql(
        """select coalesce(sum(document_amount), 0) from `tabBank Receipt`
        where docstatus = 1 and operation_kind = 'loan_received'
          and loan = %s and posting_date <= %s""",
        (loan, getdate(on_date)))[0][0])


def _repayments(loan, on_date):
    """(Σ document_amount, Σ interest_amount) of posted loan repayments."""
    row = frappe.db.sql(
        """select coalesce(sum(document_amount), 0), coalesce(sum(interest_amount), 0)
        from `tabBank Payment`
        where docstatus = 1 and operation_kind = 'loan_repayment'
          and loan = %s and posting_date <= %s""",
        (loan, getdate(on_date)))[0]
    return flt(row[0]), flt(row[1])


def principal_balance(loan, on_date):
    """Drawdowns minus principal part of repayments, documents up to the end of on_date."""
    paid, interest = _repayments(loan, on_date)
    return flt(_drawn(loan, on_date) - (paid - interest))


def interest_balance(loan, on_date):
    """Accrued interest minus interest paid by repayments; negative when overpaid."""
    accrued = flt(frappe.db.sql(
        """select coalesce(sum(r.amount_currency), 0)
        from `tabLoan Interest Accrual Row` r
        join `tabLoan Interest Accrual` a on a.name = r.parent
        where a.docstatus = 1 and r.loan = %s and a.posting_date <= %s""",
        (loan, getdate(on_date)))[0][0])
    return flt(accrued - _repayments(loan, on_date)[1])


def daily_principal(loan, date_from, date_to):
    """Principal balance at the end of each day from date_from to date_to inclusive: [(date, balance)]."""
    day, end = getdate(date_from), getdate(date_to)
    if day > end:
        return []
    balance = principal_balance(loan, add_days(day, -1))
    delta = {}
    for d, amount in frappe.db.sql(
            """select posting_date, document_amount from `tabBank Receipt`
            where docstatus = 1 and operation_kind = 'loan_received' and loan = %s
              and posting_date between %s and %s""", (loan, day, end)):
        delta[d] = delta.get(d, 0) + flt(amount)
    for d, amount, interest in frappe.db.sql(
            """select posting_date, document_amount, interest_amount from `tabBank Payment`
            where docstatus = 1 and operation_kind = 'loan_repayment' and loan = %s
              and posting_date between %s and %s""", (loan, day, end)):
        delta[d] = delta.get(d, 0) - (flt(amount) - flt(interest))
    result = []
    while day <= end:
        balance += delta.get(day, 0)
        result.append((day, flt(balance)))
        day = add_days(day, 1)
    return result
