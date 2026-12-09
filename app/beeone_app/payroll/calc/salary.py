# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Payroll Accrual: algorithm А2, the «Оклад за відпрацьованим часом» method (ZAR-052).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А2). ``amount = round(rate × worked / norm, 2)``, ``amount = rate``
when worked ≥ norm. Worked = Σ (``hours − overtime_hours − holiday_overtime_hours``) of the «worked» marks of the posted timesheets of the month
(organization and unit of the employee); without a timesheet it is the schedule norm of the days of employment in the month.
A row of a part of the month (``date_from`` / ``date_to``, the salary changed inside the month as in 1C) counts the worked
hours of its days only; the norm stays that of the whole month.
T-2586: overtime and holiday hours above norm are excluded here and paid by special_hours.
"""

import calendar
from datetime import date, timedelta
from decimal import Decimal

import frappe
from frappe.utils import flt, getdate

from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import hr_department, month_end, month_start
from beeone_app.payroll.employee_history import history, state_on
from beeone_app.payroll.work_norm import day_hours, month_norm


def _schedule(employee, last_day):
    """The work schedule valid at the end of the month (the last one set when the employee is already dismissed)."""
    state = state_on(employee, last_day)
    if state and state.get("work_schedule"):
        return state["work_schedule"]
    for row in reversed([r for r in history(employee) if getdate(r["period"]) <= last_day]):
        if row.get("work_schedule"):
            return row["work_schedule"]
    return None


def days_range(pay_period, date_from=None, date_to=None):
    """(first, last) days of the month limited by the period of the row; the whole month without one."""
    first, last = month_start(pay_period), month_end(pay_period)
    if date_from:
        first = max(first, getdate(date_from))
    if date_to:
        last = min(last, getdate(date_to))
    return first, last


def _timesheet_rows(employee, pay_period, organization, date_from=None, date_to=None):
    """Rows of the employee from the posted timesheets of the month and unit (only the days of the period of the row when
    it is given); None when there are no timesheets."""
    first, last = month_start(pay_period), month_end(pay_period)
    filters = {"docstatus": 1, "period_month": ["between", [first, last]]}
    if organization:
        filters["organization"] = organization
    department = hr_department(employee, pay_period)
    if department:
        filters["department"] = department
    sheets = frappe.get_all("Timesheet", filters=filters, pluck="name", limit_page_length=0)
    if not sheets:
        return None
    rows = frappe.get_all(
        "Timesheet Day",
        filters={"parent": ["in", sheets], "parenttype": "Timesheet", "employee": employee},
        fields=["work_date", "mark", "hours", "overtime_hours", "night_hours", "holiday_hours", "holiday_overtime_hours"],
        limit_page_length=0,
    )
    if not rows:
        return None
    if date_from or date_to:
        # the employee is in the timesheet: the days outside the period are not its time, not a missing timesheet
        start, end = days_range(pay_period, date_from, date_to)
        rows = [r for r in rows if r.work_date and start <= getdate(r.work_date) <= end]
    return rows


def _days_hours(employee, schedule, pay_period, date_from=None, date_to=None):
    """Schedule hours of the days of employment in the month (or in the period of the row), from hiring to dismissal
    inclusive; the days of the posted vacations and sick leaves are not worked (T-2559)."""
    from beeone_app.payroll.absences import absence_marks

    first, last = days_range(pay_period, date_from, date_to)
    absent = absence_marks(employee, first, last)
    records = [r for r in history(employee) if getdate(r["period"]) <= last]
    total = Decimal(0)
    for index, record in enumerate(records):
        if not record["is_working"]:
            continue
        start = max(getdate(record["period"]), first)
        end = last
        if index + 1 < len(records):
            # the day of a dismissal is the last working day (КЗпП ст. 47); a new working record starts a new period
            following = records[index + 1]
            end = min(last, getdate(following["period"]) - timedelta(days=1 if following["is_working"] else 0))
        day = start
        while day <= end:
            if day not in absent:
                total += day_hours(schedule, day)
            day += timedelta(days=1)
    return total


def calc_salary(employee, rate, pay_period, organization=None, date_from=None, date_to=None):
    """{"amount", "qty", "norm", "worked", "overtime"} of the employee for the month; ``rate`` is the monthly salary.

    ``date_from`` / ``date_to`` limit the worked hours to a part of the month; the norm is that of the whole month."""
    result = {"amount": 0, "qty": 0, "norm": 0, "worked": 0, "overtime": 0}
    if not (employee and pay_period):
        return result
    first = month_start(pay_period)
    schedule = _schedule(employee, month_end(pay_period))
    if not schedule:
        return result
    norm = flt(month_norm(schedule, first.year, first.month)["hours"], 2)
    rows = _timesheet_rows(employee, pay_period, organization, date_from, date_to)
    if rows is None:
        worked = flt(_days_hours(employee, schedule, pay_period, date_from, date_to), 2)
        overtime = 0
    else:
        worked = flt(sum(flt(r.hours) - flt(r.overtime_hours) - flt(r.get("holiday_overtime_hours")) for r in rows if r.mark == "worked"), 2)
        overtime = flt(sum(flt(r.overtime_hours) for r in rows if r.mark == "worked"), 2)
    if norm <= 0:
        amount = 0
    elif worked >= norm:
        amount = flt(rate, 2)
    else:
        amount = flt(flt(rate) * worked / norm, 2)
    return {"amount": amount, "qty": worked, "norm": norm, "worked": worked, "overtime": overtime}
