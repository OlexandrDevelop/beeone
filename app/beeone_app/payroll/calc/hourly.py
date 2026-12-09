# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Payroll Accrual: algorithm А3, the «Погодинна» method (ZAR-053).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А3). ``qty`` = Σ ``hours`` of the register «Відпрацьований час»
(``record_kind`` = hourly, ``exclude_from_payroll`` = no) in the month for the employee; ``amount = round(qty × rate, 2)``.
The register is only read: the accrual does not mark the time records.
"""

import frappe
from frappe.utils import flt


REGISTER = "Worked Time Register"


def hourly_qty(employee, pay_period, organization=None, date_from=None, date_to=None):
    """Hours of the employee in the month (or in the part of it from ``date_from`` to ``date_to``) from the register,
    without the records excluded from the payroll."""
    if not (employee and pay_period):
        return 0
    from beeone_app.payroll.calc.salary import _timesheet_rows, days_range

    rows = _timesheet_rows(employee, pay_period, organization, date_from, date_to)
    if rows is not None:
        return flt(sum(flt(r.hours) - flt(r.overtime_hours) - flt(r.get("holiday_overtime_hours"))
                       for r in rows if r.mark == "worked"), 2)
    filters = {
        "employee": employee,
        "record_kind": "hourly",
        "exclude_from_payroll": 0,
        "posting_date": ["between", list(days_range(pay_period, date_from, date_to))],
    }
    if organization:
        filters["organization"] = organization
    rows = frappe.get_all(REGISTER, filters=filters, fields=["hours"], limit_page_length=0)
    return flt(sum(flt(r.hours) for r in rows), 2)


def calc_hourly(employee, rate, pay_period, organization=None, date_from=None, date_to=None):
    """Hours and amount of the employee for the month or the part of it: {"qty", "amount"}; ``rate`` is the rate per hour
    of the plan."""
    qty = hourly_qty(employee, pay_period, organization, date_from, date_to)
    return {"qty": qty, "amount": flt(qty * flt(rate), 2)}
