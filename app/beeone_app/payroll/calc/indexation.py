# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Індексація зарплати (T-2547; Порядок проведення індексації, постанова КМУ № 1078; as 1С УТП).

Source: docs/зарплата/індексація.md.
- The base month: the month of the last raise of the salary — the latest posted «Зміна базового місяця індексації» of the
  position (and department) of the employee at the end of the month (the newly hired too); without one — the month of
  hiring.
- From the month after the base month the CPI is multiplied (`Consumer Price Index`). When the product since the base month
  or since the last crossing, rounded to 0.1 %, is above 103 % in a month M, the percent of the indexation becomes the
  product since the base month − 100 (rounded to 0.1) and applies from M + 2 (the index of M is published in M + 1); the
  counting for the next crossing starts again from M + 1.
- The amount of a month: percent × min(the salary accrued in the month (for the worked time), the living wage
  (`living_wage`) on the end of the month), as 1С.
"""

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


def base_month(employee, period):
    """The base month of the employee for the month `period`: the raise of the position, or the hiring."""
    from beeone_app.payroll.employee_history import history, state_on

    end = get_last_day(period)
    state = state_on(employee, end) or {}
    hired = None
    for row in history(employee):
        if getdate(row["period"]) > end:
            break
        if row["is_working"] and hired is None:
            hired = getdate(row["period"]).replace(day=1)
        elif not row["is_working"]:
            hired = None
    base = hired
    position, department = state.get("position"), state.get("department")
    if position:
        found = frappe.db.sql(
            """select max(r.change_date) from `tabIndexation Base Change Row` r
            join `tabIndexation Base Change` d on d.name = r.parent
            where d.docstatus = 1 and r.position = %(position)s and r.change_date <= %(end)s
            and (coalesce(r.department, '') = '' or r.department = %(department)s)""",
            {"position": position, "department": department or "", "end": end},
        )
        changed = found[0][0] if found and found[0][0] else None
        if changed:
            # the base month of the position applies to the newly hired as well (Порядок № 1078, п. 5)
            return getdate(changed).replace(day=1)
    return base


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
    """{"amount", "percent", "base_month", "base"} of the employee for the month."""
    from beeone_app.company.tax_parameters import tax_parameter

    base = base_month(employee, period)
    percent = indexation_percent(base, period)
    result = {"amount": 0.0, "percent": float(percent), "base_month": base, "base": 0.0}
    if percent <= 0:
        return result
    # the salary accrued for the worked time is the income of the month; it is indexed up to the living wage
    living = Decimal(str(tax_parameter("living_wage", organization, get_last_day(period)) or 0))
    amount_base = min(Decimal(str(salary_amount or 0)), living)
    result["base"] = float(_round(amount_base, CENT))
    result["amount"] = float(_round(amount_base * percent / 100, CENT))
    return result
