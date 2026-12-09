# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2586: special-hour pay, source contract in нарахування-зарплати.md, T-2586.

The base excludes overtime and holiday hours above norm. Night pay always stacks.
Only posted timesheets supply quantities; the policy is dated at month end.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _

KINDS = ("overtime_pay", "night_pay", "holiday_pay")
CENT = Decimal("0.01")


def validate_night_percent(value):
    percent = Decimal(str(value if value is not None else 20))
    if not percent.is_finite() or percent < 20:
        frappe.throw(_("Night pay must be at least 20%"), frappe.ValidationError)
    return percent


def night_percent(organization, period):
    from beeone_app.company.policy import policy_on_date
    from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import month_end

    policy = policy_on_date(organization, month_end(period))
    return validate_night_percent(policy.get("night_pay_percent") if policy else None)


def calculate(employee, method, rate, period, organization, date_from=None, date_to=None):
    """{kind: {"qty", "amount"}} of the special hours of the month, or of its part from ``date_from`` to ``date_to`` at
    the rate of that part (the norm of a salary is that of the whole month)."""
    from beeone_app.payroll.calc.salary import _timesheet_rows, calc_salary

    rows = _timesheet_rows(employee, period, organization, date_from, date_to)
    if not rows:
        return {}
    worked = [r for r in rows if r.mark == "worked"]
    quantities = {
        f: sum(Decimal(str(r.get(f) or 0)) for r in worked)
        for f in ("overtime_hours", "night_hours", "holiday_hours", "holiday_overtime_hours")
    }
    if not any(quantities.values()):
        return {}
    hourly = Decimal(str(rate or 0))
    if method == "salary":
        norm = Decimal(str(calc_salary(employee, rate, period, organization)["norm"]))
        if norm <= 0:
            frappe.throw(_("A positive monthly norm is required for special-hour pay"), frappe.ValidationError)
        hourly /= norm
    overtime, night, holiday, excess = (
        quantities[f] for f in ("overtime_hours", "night_hours", "holiday_hours", "holiday_overtime_hours")
    )
    amounts = (
        hourly * overtime * 2,
        hourly * night * night_percent(organization, period) / 100,
        hourly * (holiday + excess),
    )
    return {
        kind: {"qty": float(qty), "amount": float(amount.quantize(CENT, rounding=ROUND_HALF_UP))}
        for kind, qty, amount in zip(KINDS, (overtime, night, holiday), amounts)
        if amount
    }


def accrual_rows(doc, rows):
    """Append missing special-hour kinds once per employee; manual overrides survive refill."""
    if not doc.get("pay_period"):
        return []
    methods = {
        r["earning_kind"]: frappe.db.get_value("Earning Deduction Kind", r["earning_kind"], "calc_method") for r in rows
    }
    sources = {}
    for row in rows:
        if methods.get(row["earning_kind"]) in ("salary", "hourly"):
            sources.setdefault(row["employee"], []).append(row)
    existing = {(r["employee"], r["earning_kind"]) for r in rows}
    added = []
    for employee, source in sources.items():
        first = source[0]
        if _split_periods(source, methods):
            values = _split_values(employee, source, methods, doc)
        else:
            values = calculate(
                employee, methods[first["earning_kind"]], first.get("rate"), doc.pay_period, doc.get("organization")
            )
            if values and len(source) != 1:
                frappe.throw(
                    _("Multiple base pay rates for special-hour pay: {0}").format(employee), frappe.ValidationError
                )
        if not values:
            continue
        for kind, result in values.items():
            if (employee, kind) in existing:
                continue
            if not frappe.db.exists("Earning Deduction Kind", kind):
                frappe.throw(_("Special-hour earning kind is missing: {0}").format(kind), frappe.ValidationError)
            added.append(
                {
                    "employee": employee,
                    "earning_kind": kind,
                    "qty": result["qty"],
                    # Fixed-method kind: its rate is its full amount, so form edits retain fixed semantics.
                    "rate": result["amount"],
                    "amount": result["amount"],
                    "department": first.get("department"),
                    "business_line": first.get("business_line"),
                    "income_expense_item": frappe.db.get_value("Earning Deduction Kind", kind, "income_expense_item")
                    or first.get("income_expense_item"),
                    "is_manual": 0,
                }
            )
    return added


def _split_periods(source, methods):
    """True when the base rows are the periods of one month split by a rate change: one method, each with its dates."""
    return len(source) > 1 and all(r.get("date_from") for r in source) and len({methods[r["earning_kind"]] for r in source}) == 1


def _split_values(employee, source, methods, doc):
    """The special hours of every period at the rate of that period, summed by kind."""
    values = {}
    for row in source:
        part = calculate(employee, methods[row["earning_kind"]], row.get("rate"), doc.pay_period, doc.get("organization"),
                         row.get("date_from"), row.get("date_to"))
        for kind, result in part.items():
            total = values.setdefault(kind, {"qty": 0.0, "amount": 0.0})
            total["qty"] = round(total["qty"] + result["qty"], 3)
            total["amount"] = float(Decimal(str(total["amount"])) + Decimal(str(result["amount"])))
    return {kind: result for kind, result in values.items() if result["amount"]}
