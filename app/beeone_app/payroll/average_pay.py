# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Average daily pay of an employee for the last 12 months (ZAR-097).

Source: docs/зарплата/інвентаризація-резерву-відпусток.md (ТЧ «Невикористані відпустки»), Порядок обчислення
середньої заробітної плати (ПКМУ № 100): the pay accrued over the calculation period divided by the working days
of the norm of the months the employee worked. Vacation pay itself is not part of the pay.
"""

import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import add_months, get_first_day, get_last_day, getdate

from beeone_app.payroll import employee_history, work_norm

PERIOD_MONTHS = 12
VACATION_KIND = "vacation_pay"
CENT = Decimal("0.01")


def _dec(value):
    return Decimal(str(value or 0))


def period_months(on_date, months=PERIOD_MONTHS):
    """First days of the last `months` calendar months, the month of the date included, oldest first."""
    last = get_first_day(getdate(on_date))
    return [add_months(last, -shift) for shift in range(months - 1, -1, -1)]


def _weekdays(year, month):
    return sum(1 for number in range(1, calendar.monthrange(year, month)[1] + 1) if date(year, month, number).isoweekday() < 6)


def _month_days(schedule, month):
    if schedule:
        try:
            return work_norm.month_norm(schedule, month.year, month.month)["days"]
        except Exception:
            pass
    return _weekdays(month.year, month.month)


def worked_days(employee, on_date, months=PERIOD_MONTHS):
    """Working days of the norm over the months of the period in which the employee was in work at the end of the month."""
    total = 0
    for month in period_months(on_date, months):
        state = employee_history.state_on(employee, get_last_day(month))
        if state and state["is_working"]:
            total += _month_days(state["work_schedule"], month)
    return total


def earned(employee, organization, on_date, months=PERIOD_MONTHS):
    """Pay accrued in the posted Payroll Accruals of the period, vacation pay excluded."""
    first = period_months(on_date, months)[0]
    row = frappe.db.sql(
        """select coalesce(sum(i.amount), 0)
        from `tabPayroll Accrual Item` i join `tabPayroll Accrual` a on a.name = i.parent
        where a.docstatus = 1 and a.organization = %(organization)s and i.employee = %(employee)s
          and a.pay_period >= %(first)s and a.pay_period <= %(last)s and i.earning_kind != %(kind)s""",
        {"organization": organization, "employee": employee, "first": first, "last": getdate(on_date), "kind": VACATION_KIND},
    )
    return _dec(row[0][0]) if row else Decimal(0)


def average_daily_pay(employee, organization, on_date, months=PERIOD_MONTHS):
    """Pay of the last 12 months / working days of the worked months, rounded to cents; 0 without worked days."""
    days = worked_days(employee, on_date, months)
    if not days:
        return Decimal(0)
    return (earned(employee, organization, on_date, months) / Decimal(days)).quantize(CENT, ROUND_HALF_UP)
