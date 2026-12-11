# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Індексація зарплати (T-2547; Порядок проведення індексації, постанова КМУ № 1078; as 1С УТП).

Source: docs/зарплата/індексація.md.
- The base month: the month of the last raise of the salary — the latest posted «Зміна базового місяця індексації» of the
  position (and department) of the employee at the end of the month (the newly hired too); without one — the latest raise
  of the planned rate of the employee after the hiring, else the raise of the position salary in the staffing table not
  later than the hiring month, else the month of hiring (T-2830).
- The fixed indexation (п. 5, T-2830): a raise below the indexation of the month of the raise leaves the difference.
- From the month after the base month the CPI is multiplied (`Consumer Price Index`). When the product since the base month
  or since the last crossing, rounded to 0.1 %, is above 103 % in a month M, the percent of the indexation becomes the
  product since the base month − 100 (rounded to 0.1) and applies from M + 2 (the index of M is published in M + 1); the
  counting for the next crossing starts again from M + 1.
- The amount of a month: percent × min(the pay accrued in the month for the worked time — salary, hourly, piecework, the
  living wage (`living_wage`) on the end of the month), as 1С, + the fixed amount.
"""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import add_months, get_last_day, getdate

THRESHOLD = Decimal("103")
TENTH = Decimal("0.1")
CENT = Decimal("0.01")


def _round(value, step=TENTH):
    return Decimal(value).quantize(step, rounding=ROUND_HALF_UP)


def _cpi():
    cache = getattr(frappe.local, "hf_cpi_cache", None)
    if cache is None:
        cache = {getdate(m).replace(day=1): Decimal(str(v)) for m, v in frappe.get_all(
            "Consumer Price Index", fields=["month", "index_value"], as_list=True, limit_page_length=0)}
        frappe.local.hf_cpi_cache = cache
    return cache


def clear_cache():
    frappe.local.hf_cpi_cache = None


RATE_METHODS = ("salary", "hourly")  # the planned rates whose raise moves the base month (T-2830)


def _hired(employee, end):
    """The first day of the current employment of the employee at `end`, or None."""
    from beeone_app.payroll.employee_history import history

    hired = None
    for row in history(employee):
        if getdate(row["period"]) > end:
            break
        if row["is_working"] and hired is None:
            hired = getdate(row["period"])
        elif not row["is_working"]:
            hired = None
    return hired


def _position_change(position, department, end):
    """The month of the latest «Зміна базового місяця індексації» of the position not after `end`, or None."""
    if not position:
        return None
    found = frappe.db.sql(
        """select max(r.change_date) from `tabIndexation Base Change Row` r
        join `tabIndexation Base Change` d on d.name = r.parent
        where d.docstatus = 1 and r.position = %(position)s and r.change_date <= %(end)s
        and (coalesce(r.department, '') = '' or r.department = %(department)s)""",
        {"position": position, "department": department or "", "end": end},
    )
    return getdate(found[0][0]).replace(day=1) if found and found[0][0] else None


def _staffing_raise(position, department, end):
    """T-2830 (п. 5 Порядку № 1078, the newly hired): the month of the latest raise of the salary of the position in the
    posted staffing tables not after `end` (the salary is higher than in the previous table), or None."""
    if not position or not frappe.db.table_exists("Staffing Table"):
        return None
    rows = frappe.db.sql(
        """select d.effective_date, max(r.salary) from `tabStaffing Table Row` r
        join `tabStaffing Table` d on d.name = r.parent
        where d.docstatus = 1 and r.position = %(position)s and d.effective_date <= %(end)s
        and (coalesce(r.department, '') = '' or r.department = %(department)s)
        group by d.effective_date order by d.effective_date""",
        {"position": position, "department": department or "", "end": end},
    )
    raised, previous = None, None
    for day, salary in rows:
        if previous is not None and Decimal(str(salary or 0)) > previous:
            raised = getdate(day).replace(day=1)
        previous = Decimal(str(salary or 0))
    return raised


def planned_rate(employee, day):
    """The planned monthly rate of the employee on the day: Σ salary + Σ hourly rate × the norm hours of the month."""
    from beeone_app.payroll.planned import planned_on

    methods = dict(frappe.get_all("Earning Deduction Kind", filters={"calc_method": ("in", RATE_METHODS)},
                                  fields=["name", "calc_method"], as_list=True))
    total = Decimal(0)
    for row in planned_on(employee, day):
        method = methods.get(row["earning_kind"])
        if method == "salary":
            total += Decimal(str(row["amount"] or 0))
        elif method == "hourly":
            total += Decimal(str(row["amount"] or 0)) * _norm_hours(employee, day)
    return total


def _norm_hours(employee, day):
    from beeone_app.payroll.calc.salary import _schedule
    from beeone_app.payroll.work_norm import month_norm

    schedule = _schedule(employee, get_last_day(day))
    if not schedule:
        return Decimal(0)
    return Decimal(str(month_norm(schedule, getdate(day).year, getdate(day).month)["hours"] or 0))


def _own_raise(employee, hired, end):
    """T-2830: the month of the latest raise of the planned rate of the employee after the hiring month, or None."""
    periods = sorted({getdate(p) for p in frappe.get_all(
        "Planned Earnings", filters={"employee": employee, "period": ("between", [hired, end])}, pluck="period")})
    raised = None
    for day in periods:
        month = day.replace(day=1)
        if month <= hired.replace(day=1):
            continue
        if planned_rate(employee, day) > planned_rate(employee, day - timedelta(days=1)):
            raised = month
    return raised


def base_month(employee, period):
    """The base month of the employee for the month `period` (docs/зарплата/індексація.md, Алгоритм 1): the raise of the
    position, else the latest raise of the own planned rate after the hiring, else the raise of the salary of the
    position in the staffing table not later than the hiring month (the newly hired, п. 5), else the hiring month."""
    from beeone_app.payroll.employee_history import state_on

    end = get_last_day(period)
    state = state_on(employee, end) or {}
    position, department = state.get("position"), state.get("department")
    changed = _position_change(position, department, end)
    if changed:
        # the base month of the position applies to the newly hired as well (Порядок № 1078, п. 5)
        return changed
    hired = _hired(employee, end)
    if not hired:
        return None
    own = _own_raise(employee, hired, end)
    if own:
        return own
    return _staffing_raise(position, department, get_last_day(hired)) or hired.replace(day=1)


def fixed_amount(employee, base, organization):
    """T-2830 (п. 5 Порядку № 1078): the fixed indexation of the base month `base` (Decimal).

    When the raise of the rate in the base month is below the indexation the employee had in that month by the previous
    base month, the difference stays as a fixed amount paid from the base month on. The indexation of the month is
    percent(previous base) × min(the rate before the raise, the living wage) + the fixed amount of the previous base."""
    from beeone_app.company.tax_parameters import tax_parameter

    if not base:
        return Decimal(0)
    hired = _hired(employee, get_last_day(base))
    if not hired or base <= hired.replace(day=1):
        return Decimal(0)
    before = base - timedelta(days=1)
    previous = base_month(employee, before)
    percent = indexation_percent(previous, base)
    earlier = fixed_amount(employee, previous, organization)  # a fixed amount of an earlier raise is a part of it
    if percent <= 0 and not earlier:
        return Decimal(0)
    old_rate, new_rate = planned_rate(employee, before), planned_rate(employee, get_last_day(base))
    living = Decimal(str(tax_parameter("living_wage", organization, get_last_day(base)) or 0))
    old_indexation = _round(min(old_rate, living) * percent / 100, CENT) + earlier
    raised = max(new_rate - old_rate, Decimal(0))
    return old_indexation - raised if raised < old_indexation else Decimal(0)


def indexation_percent(base, period):
    """The percent of the indexation (Decimal) in force in the month `period` for the base month `base`."""
    if not base:
        return Decimal(0)
    cpi = _cpi()
    period = getdate(period).replace(day=1)
    total, since, percent = Decimal(1), Decimal(1), Decimal(0)
    month = add_months(base, 1)
    while add_months(month, 2) <= period:
        value = cpi.get(getdate(month))
        if value is None:
            break  # the index is not entered yet: the indexation stays as it is
        total *= value
        since *= value
        if _round(since * 100) > THRESHOLD:
            percent = _round(total * 100) - 100
            since = Decimal(1)
        month = getdate(add_months(month, 1))
    return percent


def calc_indexation(employee, period, organization, salary_amount, worked=None, norm=None):
    """{"amount", "percent", "base_month", "base", "fixed"} of the employee for the month.

    `salary_amount` is the pay of the month for the worked time of every kind of pay (salary, hourly, piecework); the
    fixed amount (T-2830) is added in proportion to the worked time (`worked` / `norm`, in full without them)."""
    from beeone_app.company.tax_parameters import tax_parameter

    base = base_month(employee, period)
    percent = indexation_percent(base, period)
    fixed = fixed_amount(employee, base, organization)
    if fixed and worked is not None and norm:
        fixed = _round(fixed * min(Decimal(str(worked)) / Decimal(str(norm)), Decimal(1)), CENT)
    result = {"amount": 0.0, "percent": float(percent), "base_month": base, "base": 0.0, "fixed": float(fixed)}
    if percent <= 0 and fixed <= 0:
        return result
    # the pay accrued for the worked time is the income of the month; it is indexed up to the living wage
    living = Decimal(str(tax_parameter("living_wage", organization, get_last_day(period)) or 0))
    amount_base = min(Decimal(str(salary_amount or 0)), living)
    result["base"] = float(_round(amount_base, CENT))
    result["amount"] = float(_round(amount_base * percent / 100, CENT) + fixed)
    return result
