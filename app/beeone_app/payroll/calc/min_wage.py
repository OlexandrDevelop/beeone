# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2597: the minimum wage top-up (ст. 3-1 Закону «Про оплату праці»), source contract in нарахування-зарплати.md
(А4а and the section T-2597).

minimum = min_wage × worked / full-time norm (min_wage when the norm is met); the top-up is what the accruals without
``min_wage_excluded`` of the month lack to it. The row is rebuilt before PIT, military levy and SSC, so it is in their bases.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import getdate

KIND = "min_wage_topup"
EARNING_KIND = "Earning Deduction Kind"
ELIGIBLE = ("main", "part_time")
CENT = Decimal("0.01")


def _money(value):
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _employment_type(employee, last_day):
    from beeone_app.payroll.employee_history import history

    for record in reversed([r for r in history(employee) if getdate(r["period"]) <= last_day]):
        if record.get("employment_type"):
            return record["employment_type"]
    return frappe.db.get_value("Employee", employee, "employment_type")


def month_minimum(employee, pay_period, organization, hourly=False):
    """{"minimum", "worked", "norm"} of the employee for the month as Decimals, or None when no top-up applies.

    Worked hours are those of А3 for an hourly employee and of А2 otherwise; the norm is that of the full-time schedule of
    a part-time schedule (Work Schedule.full_time_schedule), else of the employee's own schedule."""
    from beeone_app.company.tax_parameters import tax_parameter
    from beeone_app.payroll.calc.hourly import hourly_qty
    from beeone_app.payroll.calc.salary import _schedule, calc_salary
    from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import month_end
    from beeone_app.payroll.work_norm import month_norm

    last = month_end(pay_period)
    if _employment_type(employee, last) not in ELIGIBLE:
        return None
    min_wage = Decimal(str(tax_parameter("min_wage", organization, last) or 0))
    schedule = _schedule(employee, last)
    if min_wage <= 0 or not schedule:
        return None
    full_time = frappe.db.get_value("Work Schedule", schedule, "full_time_schedule") or schedule
    norm = Decimal(str(month_norm(full_time, last.year, last.month)["hours"]))
    if norm <= 0:
        return None
    if hourly:
        worked = Decimal(str(hourly_qty(employee, pay_period, organization)))
    else:
        worked = Decimal(str(calc_salary(employee, 0, pay_period, organization)["worked"]))
    minimum = min_wage if worked >= norm else _money(min_wage * worked / norm)
    return {"minimum": minimum, "worked": worked, "norm": norm}


class _Kinds(dict):
    def __missing__(self, name):
        value = frappe.db.get_value(EARNING_KIND, name, ["calc_method", "min_wage_excluded"], as_dict=True)
        self[name] = value or frappe._dict()
        return self[name]


def _compared(rows, kinds):
    """The accrual rows that are compared with the minimum: kinds without ``min_wage_excluded``, the top-up itself aside."""
    return [r for r in rows if r.earning_kind != KIND and not kinds[r.earning_kind].min_wage_excluded]


def topup(doc, employee, kinds=None):
    """{"qty", "amount"} of the automatic top-up row of the employee in the document, or None without a top-up."""
    from beeone_app.payroll.calc.month_totals import posted_month_totals

    kinds = kinds if kinds is not None else _Kinds()
    rows = [r for r in doc.get("accruals") or [] if r.get("employee") == employee and r.get("earning_kind")]
    hourly = any(kinds[r.earning_kind].calc_method == "hourly" for r in rows)
    month = month_minimum(employee, doc.pay_period, doc.get("organization"), hourly)
    if not month:
        return None
    compared = sum((Decimal(str(r.get("amount") or 0)) for r in _compared(rows, kinds)), Decimal(0))
    posted = posted_month_totals(
        doc.organization, employee, doc.pay_period, exclude_document=None if doc.is_new() else doc.name
    )
    month_topup = max(Decimal(0), month["minimum"] - compared - posted["min_wage_base"])
    amount = _money(month_topup - posted["min_wage_topup"])
    if not amount:
        return None
    # T-2830: a negative amount is the storno of the top-up of earlier documents of the month (the month reached the minimum)
    return {"qty": float(month["worked"]), "amount": float(amount)}


def is_auto_storno(doc, row):
    """True when the row is the automatic storno of the top-up (T-2830): it equals what ``topup`` gives now."""
    if row.get("earning_kind") != KIND or row.get("is_manual") or Decimal(str(row.get("amount") or 0)) >= 0:
        return False
    values = topup(doc, row.employee)
    return bool(values) and _money(values["amount"]) == _money(row.amount)


def rebuild(doc):
    """Replace the automatic top-up rows of the document; a row changed by hand (``is_manual``) is kept as it is.

    The new row follows the last row of the employee; its analytics are those of the first compared row."""
    if not doc.get("pay_period") or frappe.flags.get("in_migration_utp"):
        return
    accruals = list(doc.get("accruals") or [])
    manual = {r.employee for r in accruals if r.get("earning_kind") == KIND and r.get("is_manual")}
    kept = [r for r in accruals if r.get("earning_kind") != KIND or r.get("is_manual")]
    kinds = _Kinds()
    added = {}
    for employee in dict.fromkeys(r.employee for r in kept if r.get("employee")):
        if employee in manual:
            continue
        values = topup(doc, employee, kinds)
        if not values:
            continue
        if not frappe.db.exists(EARNING_KIND, KIND):
            frappe.throw(frappe._("Minimum wage top-up earning kind is missing: {0}").format(KIND), frappe.ValidationError)
        own = [r for r in kept if r.get("employee") == employee and r.get("earning_kind")]
        source = (_compared(own, kinds) or own)[0]
        added[employee] = {
            "employee": employee,
            "earning_kind": KIND,
            "qty": values["qty"],
            # Fixed-method kind: its rate is its full amount, as the special-hour rows (the storno keeps rate ≥ 0).
            "rate": abs(values["amount"]),
            "amount": values["amount"],
            "department": source.get("department"),
            "business_line": source.get("business_line"),
            "income_expense_item": frappe.db.get_value(EARNING_KIND, KIND, "income_expense_item")
            or source.get("income_expense_item"),
            "production_order": source.get("production_order"),
            "is_manual": 0,
        }
    last = {r.employee: index for index, r in enumerate(kept) if r.get("employee")}
    rows = []
    for index, row in enumerate(kept):
        rows.append(row)
        if row.get("employee") in added and last[row.employee] == index:
            rows.append(added.pop(row.employee))
    doc.set("accruals", [])
    for index, row in enumerate(rows, 1):
        child = doc.append("accruals", row)
        child.idx = index
