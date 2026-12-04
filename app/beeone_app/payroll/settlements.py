# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Queries of the register Payroll Settlements (ZAR-046): debt on a date, balance by months, turnover and the payout warning.

The balance is positive while the organization owes the employee; a payout above the debt is only warned about and the
balance goes negative (an advance). A payout is stored with the minus sign (docs/05-платформа.md «Знак видатку»), so
the balance is the plain sum of `amount`; the turnover reports the expense as a positive number."""

from decimal import Decimal

import frappe
from frappe import _

REGISTER = "Payroll Settlements"
PAYOUT_MESSAGE = "Сума виплати „{0}“ перевищує борг ({1})"


def _month_start(value):
    return frappe.utils.get_first_day(frappe.utils.getdate(value))


def _dec(value):
    return Decimal(str(value or 0))


def _conditions(organization, employee=None, pay_period=None):
    conditions = ["organization = %(organization)s"]
    values = {"organization": organization}
    if employee:
        conditions.append("employee = %(employee)s")
        values["employee"] = employee
    if pay_period:
        conditions.append("pay_period = %(pay_period)s")
        values["pay_period"] = _month_start(pay_period)
    return conditions, values


def debt_on(organization, date, employee=None, pay_period=None):
    """Balance by employees and months of accrual at the end of the day; zero balances are not returned."""
    conditions, values = _conditions(organization, employee, pay_period)
    values["date"] = frappe.utils.getdate(date)
    rows = frappe.db.sql(
        f"""select employee, pay_period, sum(amount) as amount from `tab{REGISTER}`
        where {" and ".join(conditions)} and posting_date <= %(date)s
        group by employee, pay_period
        having sum(amount) != 0
        order by employee, pay_period""",
        values,
        as_dict=True,
    )
    return [{"employee": r.employee, "pay_period": r.pay_period, "amount": _dec(r.amount)} for r in rows]


def debt_for(employee, pay_period, date, organization=None):
    """Balance of the employee for the month of accrual at the end of the day; the organization narrows it when given."""
    conditions = ["employee = %(employee)s", "pay_period = %(pay_period)s", "posting_date <= %(date)s"]
    values = {"employee": employee, "pay_period": _month_start(pay_period), "date": frappe.utils.getdate(date)}
    if organization:
        conditions.append("organization = %(organization)s")
        values["organization"] = organization
    rows = frappe.db.sql(
        f"select sum(amount) from `tab{REGISTER}` where {' and '.join(conditions)}", values
    )
    return _dec(rows[0][0] if rows else 0)


def turnover(organization, date_from, date_to, employee=None):
    """Receipt and expense of the period (both dates included) as {receipt, expense}; with a split by employees and months in `rows`."""
    conditions, values = _conditions(organization, employee)
    values.update({"date_from": frappe.utils.getdate(date_from), "date_to": frappe.utils.getdate(date_to)})
    rows = frappe.db.sql(
        f"""select employee, pay_period,
            sum(case when direction = 'receipt' then amount else 0 end) as receipt,
            -sum(case when direction = 'expense' then amount else 0 end) as expense
        from `tab{REGISTER}`
        where {" and ".join(conditions)} and posting_date >= %(date_from)s and posting_date <= %(date_to)s
        group by employee, pay_period order by employee, pay_period""",
        values,
        as_dict=True,
    )
    items = [
        {"employee": r.employee, "pay_period": r.pay_period, "receipt": _dec(r.receipt), "expense": _dec(r.expense)}
        for r in rows
    ]
    return {
        "receipt": sum((i["receipt"] for i in items), Decimal(0)),
        "expense": sum((i["expense"] for i in items), Decimal(0)),
        "rows": items,
    }


def total_debt(organization, date):
    """Sum of all balances of the organization at the end of the day (control ratio with the account 661)."""
    return sum((r["amount"] for r in debt_on(organization, date)), Decimal(0))


def _format_amount(value):
    from beeone_app.core.localization import format_number

    return format_number(value)


def check_payout(employee, pay_period, amount, organization, date):
    """Warning text when the payout is above the debt of the employee for the month, else None. It never blocks posting."""
    debt = debt_for(employee, pay_period, date, organization)
    if _dec(amount) <= debt:
        return None
    return _(PAYOUT_MESSAGE).format(_employee_title(employee), _format_amount(debt))


def _employee_title(employee):
    return frappe.db.get_value("Employee", employee, "title") or employee
