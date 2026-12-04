# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Accrual: algorithm А4, the «Відсоток від бази» method (ZAR-056).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А4). ``qty`` = Σ ``amount`` of the rows of the document of
the same employee whose kind is in ``base_kinds`` of the kind of the row; ``amount = round(qty × percent / 100, 2)``,
half up. Rows are counted in the order of ``calc_order`` of the kind (dependent kinds after their bases); rows with
``is_manual`` are not recalculated automatically.
"""

import frappe
from frappe.utils import flt

from beeone_app.payroll.calc.sales_percent import calc_percent_amount

KIND = "Earning Deduction Kind"
METHOD = "percent_of_base"


def base_kinds(kind):
    """Kinds that make the base of the kind."""
    if not kind:
        return set()
    return set(frappe.get_all("Earning Deduction Base", filters={"parent": kind}, pluck="base_kind"))


def calc_percent_of_base(doc, row, percent=None):
    """Base and the percent of it for the row: {"qty", "amount"}; an empty base gives zeros."""
    if percent is None:
        from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import plan_percent

        percent = plan_percent(doc, row)
    kinds = base_kinds(row.get("earning_kind"))
    employee = row.get("employee")
    qty = 0
    if employee and kinds:
        qty = flt(
            sum(
                flt(r.get("amount"))
                for r in doc.get("accruals") or []
                if r is not row and r.get("employee") == employee and r.get("earning_kind") in kinds
            ),
            2,
        )
    return {"qty": qty, "amount": calc_percent_amount(qty, percent)}


def apply_percent_of_base(doc, row, recalc_qty=True):
    """Sets qty and amount of a «Відсоток від бази» row; with ``recalc_qty`` false the quantity is kept."""
    if row is None or not row.get("earning_kind"):
        return
    if frappe.db.get_value(KIND, row.get("earning_kind"), "calc_method") != METHOD:
        return
    if not (row.get("employee") and doc.get("pay_period")):
        return
    if recalc_qty:
        result = calc_percent_of_base(doc, row)
        row.qty, row.amount = result["qty"], result["amount"]
    else:
        from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import plan_percent

        row.amount = calc_percent_amount(row.get("qty"), plan_percent(doc, row))


def recalc_dependents(doc, employee, changed=None):
    """Cascade: recalculates the non-manual «Відсоток від бази» rows of the employee in the order of ``calc_order``."""
    if not employee:
        return
    rows = [r for r in doc.get("accruals") or [] if r.get("employee") == employee and r is not changed]
    kinds = {r.get("earning_kind") for r in rows if r.get("earning_kind")}
    info = {
        k.name: k
        for k in frappe.get_all(KIND, filters={"name": ["in", list(kinds) or [""]]}, fields=["name", "calc_method", "calc_order"])
    }
    targets = [
        r
        for r in rows
        if info.get(r.get("earning_kind")) and info[r.get("earning_kind")].calc_method == METHOD and not r.get("is_manual")
    ]
    targets.sort(key=lambda r: (flt(info[r.get("earning_kind")].calc_order), r.get("idx") or 0))
    for r in targets:
        apply_percent_of_base(doc, r)
