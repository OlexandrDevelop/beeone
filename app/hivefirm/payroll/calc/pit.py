# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""A5 «ПДФО»: base, rate and amount of the personal income tax of an employee (ZAR-057).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А5). The tax is counted by the cumulative total of the
month: pit_month = round(max(base_month, 0) × rate / 100, 2); the row gets pit_month minus what is already withheld.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from hivefirm.payroll.calc.month_totals import posted_month_totals
from hivefirm.payroll.rates import rate_for_month

KIND = "pit"
CENT = Decimal("0.01")


def money(value):
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def document_taxable(doc, employee):
    """Sum of the taxable accrual rows of the employee in the document, or None when there is no such row."""
    kinds = {}
    total = Decimal(0)
    found = False
    for row in doc.get("accruals") or []:
        if row.get("employee") != employee or not row.get("earning_kind"):
            continue
        if row.earning_kind not in kinds:
            kinds[row.earning_kind] = frappe.db.get_value("Earning Deduction Kind", row.earning_kind, "is_taxable")
        if kinds[row.earning_kind]:
            total += Decimal(str(row.get("amount") or 0))
            found = True
    return total if found else None


def calc_pit(doc, employee):
    """{"base_amount", "rate_percent", "amount"} of the employee for the document, or None without taxable rows."""
    base = document_taxable(doc, employee)
    if base is None:
        return None
    period = frappe.utils.getdate(doc.pay_period)
    rate = rate_for_month(KIND, period.year, period.month)["rate"]
    posted = posted_month_totals(
        doc.organization, employee, period, exclude_document=None if doc.is_new() else doc.name
    )
    month_base = max(posted["taxable"] + base, Decimal(0))
    amount = money(month_base * rate / 100) - posted["pit"]
    return {"base_amount": money(base), "rate_percent": rate, "amount": money(amount)}


def recalc_amount(base_amount, rate_percent):
    """Amount of a deduction row changed by hand: round(base × rate / 100, 2)."""
    return money(Decimal(str(base_amount or 0)) * Decimal(str(rate_percent or 0)) / 100)
