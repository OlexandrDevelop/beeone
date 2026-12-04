"""Dated disability evidence and employment used by payroll and tax reporting (T-2585)."""

from datetime import date
import re

import frappe
from frappe import _
from frappe.utils import getdate, get_first_day, get_last_day


def employment_on(employee, on_date):
    from beeone_app.payroll.employee_history import state_on

    state = state_on(employee, on_date)
    return (state or {}).get("employment_type") or frappe.db.get_value("Employee", employee, "employment_type")


def disability_intervals(employee):
    individual = frappe.db.get_value("Employee", employee, "individual")
    if not individual:
        return []
    return [(max(getdate(r.valid_from), getdate(r.received_on)),
             getdate(r.valid_to) if r.valid_to else date.max)
            for r in frappe.get_all("Individual Disability Period", filters={
                "parent": individual, "parenttype": "Individual", "parentfield": "disability_periods"},
                fields=["valid_from", "valid_to", "received_on"])]


def disabled_on(employee, on_date):
    day = getdate(on_date)
    return any(start <= day <= end for start, end in disability_intervals(employee))


def disabled_month(employee, period):
    """Whole-month automatic tariff; a transition requires explicit split contribution bases."""
    from beeone_app.payroll.employee_history import history

    first, last = get_first_day(period), get_last_day(period)
    intervals = disability_intervals(employee)
    records = history(employee)
    days = []
    for d in range(1, last.day + 1):
        day = date(first.year, first.month, d)
        states = [r for r in records if getdate(r.period) <= day]
        if not records or (states and states[-1].is_working):
            days.append(day)
    if not days:
        days = [date(first.year, first.month, d) for d in range(1, last.day + 1)]
    covered = [any(start <= day <= end for start, end in intervals) for day in days]
    if any(covered) and not all(covered):
        frappe.throw(_("Disability changes within the pay month: enter split SSC contributions manually"))
    return all(covered)


def validate_disability(doc):
    for row in doc.get("disability_periods") or []:
        if not (row.valid_from and row.received_on and row.evidence):
            frappe.throw(_("Disability dates and evidence are required"))
    periods = sorted(doc.get("disability_periods") or [], key=lambda r: getdate(r.valid_from))
    previous_end = None
    for row in periods:
        start = getdate(row.valid_from)
        end = getdate(row.valid_to) if row.valid_to else date.max
        if end < start or (previous_end and start <= previous_end):
            frappe.throw(_("Disability periods must be ordered, non-overlapping date ranges"))
        previous_end = end


def validate_special_service(doc):
    seen = []
    for row in doc.get("special_service") or []:
        start, end = getdate(row.date_from), getdate(row.date_to)
        if start > end or (start.year, start.month) != (end.year, end.month):
            frappe.throw(_("Special service must cover a date range within one month"))
        code = row.basis_code or ""
        if not re.fullmatch(r"[А-ЯІЇЄҐA-Z0-9]{8}", code):
            frappe.throw(_("Special service basis code must contain eight letters or digits"))
        if any(c == code and start <= b and end >= a for c, a, b in seen):
            frappe.throw(_("Special service periods for the same basis must not overlap"))
        seen.append((code, start, end))
        values = [row.get(k) or 0 for k in ("days", "hours", "minutes", "norm_days", "norm_hours", "norm_minutes")]
        days, hours, minutes, norm_days, norm_hours, norm_minutes = values
        if (any(v < 0 for v in values) or minutes > 59 or norm_minutes > 59
                or days > (end - start).days + 1 or norm_days > get_last_day(start).day
                or bool(days) == bool(hours or minutes)
                or bool(norm_days) != bool(days) or bool(norm_hours or norm_minutes) != bool(hours or minutes)
                or (days and days > norm_days) or (hours * 60 + minutes > norm_hours * 60 + norm_minutes)):
            frappe.throw(_("Specify special service duration and monthly norm in either days or hours and minutes"))
