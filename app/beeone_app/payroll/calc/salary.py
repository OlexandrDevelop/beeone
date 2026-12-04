# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Accrual: algorithm А2, the «Оклад за відпрацьованим часом» method (ZAR-052).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А2). ``amount = round(rate × worked / norm, 2)``, ``amount = rate``
when worked ≥ norm. Worked = Σ (``hours − overtime_hours − holiday_overtime_hours``) of the «worked» marks of the posted timesheets of the month
(organization and unit of the employee); without a timesheet it is the schedule norm of the days of employment in the month.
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


def _timesheet_rows(employee, pay_period, organization):
    """Rows of the employee from the posted timesheets of the month and unit; None when there are none."""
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
        fields=["mark", "hours", "overtime_hours", "night_hours", "holiday_hours", "holiday_overtime_hours"],
        limit_page_length=0,
    )
    return rows or None


def _days_hours(employee, schedule, pay_period):
    """Schedule hours of the days of employment in the month, from hiring to dismissal inclusive; the days of the posted
    vacations and sick leaves are not worked (T-2559)."""
    from beeone_app.payroll.absences import absence_marks

    first, last = month_start(pay_period), month_end(pay_period)
    absent = absence_marks(employee, first, last)
    records = [r for r in history(employee) if getdate(r["period"]) <= last]
    total = Decimal(0)
    for index, record in enumerate(records):
        if not record["is_working"]:
            continue
        start = max(getdate(record["period"]), first)
        end = last
        if index + 1 < len(records):
            end = min(last, getdate(records[index + 1]["period"]) - timedelta(days=1))
        day = start
        while day <= end:
            if day not in absent:
                total += day_hours(schedule, day)
            day += timedelta(days=1)
    return total


def calc_salary(employee, rate, pay_period, organization=None):
    """{"amount", "qty", "norm", "worked", "overtime"} of the employee for the month; ``rate`` is the monthly salary."""
    result = {"amount": 0, "qty": 0, "norm": 0, "worked": 0, "overtime": 0}
    if not (employee and pay_period):
        return result
    first = month_start(pay_period)
    schedule = _schedule(employee, month_end(pay_period))
    if not schedule:
        return result
    norm = flt(month_norm(schedule, first.year, first.month)["hours"], 2)
    rows = _timesheet_rows(employee, pay_period, organization)
    if rows is None:
        worked = flt(_days_hours(employee, schedule, pay_period), 2)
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
