# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""A8 «Розподіл внеску за аналітикою витрат»: the contribution of an employee by the cost analytics (ZAR-061).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А8). The contribution rows of the employee are one per
combination (department, business_line, income_expense_item, production_order) of the accrual rows that are in the
ssc base. The amount and the base are shared in proportion to the sums of the accrual rows of the combination; the
rounding remainder goes to the last row.
"""

from decimal import Decimal

import frappe

from beeone_app.payroll.absences import expense_account
from beeone_app.payroll.calc.pit import money
from beeone_app.payroll.calc.ssc import KIND, employee_rates

ANALYTICS = ("department", "business_line", "income_expense_item", "production_order")
# T-2829: the ЄСВ of the employer's sick days goes with them to 949 (лікарняний.md)
ACCOUNT = "expense_account"


def _combinations(doc, employee):
    """{analytics key: sum of the in_ssc_base accrual amounts}, in the order of the first appearance."""
    kinds = {}
    combos = {}
    for row in doc.get("accruals") or []:
        if row.get("employee") != employee or not row.get("earning_kind"):
            continue
        if row.earning_kind not in kinds:
            kinds[row.earning_kind] = frappe.db.get_value("Earning Deduction Kind", row.earning_kind, "in_ssc_base")
        if not kinds[row.earning_kind]:
            continue
        key = tuple(row.get(field) for field in ANALYTICS) + (expense_account(row),)
        combos[key] = combos.get(key, Decimal(0)) + Decimal(str(row.get("amount") or 0))
    return combos


def _share(total, weights):
    """Parts of `total` in proportion to `weights`, rounded; the remainder goes to the last part."""
    parts = []
    weight_sum = sum(weights)
    if not weight_sum:
        weights, weight_sum = [Decimal(1)] * len(weights), Decimal(len(weights))
    for weight in weights[:-1]:
        parts.append(money(total * weight / weight_sum))
    parts.append(money(total - sum(parts)))
    return parts


def distribute_ssc(doc, employee, ssc_amount, effective_base, kind=KIND):
    """Replace the contribution rows of the employee and kind by the rows by analytics; returns the new rows."""
    kept = [r for r in doc.get("contributions") or [] if not (r.employee == employee and r.earning_kind == kind)]
    doc.set("contributions", kept)
    combos = _combinations(doc, employee)
    if not combos:
        return []
    period = frappe.utils.getdate(doc.pay_period)
    rate = employee_rates(employee, period, kind)["rate"]
    weights = list(combos.values())
    amounts = _share(Decimal(str(ssc_amount)), weights)
    bases = _share(Decimal(str(effective_base)), weights)
    has_order = frappe.get_meta("Payroll Accrual Contribution").has_field("production_order")
    rows = []
    for key, amount, base in zip(combos, amounts, bases):
        values = {"employee": employee, "earning_kind": kind, "base_amount": base, "rate_percent": rate, "amount": amount}
        for field, value in zip(ANALYTICS, key):
            if field != "production_order" or has_order:
                values[field] = value
        if key[-1]:
            values[ACCOUNT] = key[-1]
        rows.append(doc.append("contributions", values))
    return rows


def redistribute_ssc(doc, employee, kind=KIND):
    """Redistribute the existing contribution of the employee by the changed analytics; the totals are kept."""
    existing = [r for r in doc.get("contributions") or [] if r.employee == employee and r.earning_kind == kind]
    if not existing:
        return
    amount = sum(Decimal(str(r.amount or 0)) for r in existing)
    base = sum(Decimal(str(r.base_amount or 0)) for r in existing)
    distribute_ssc(doc, employee, amount, base, kind)
