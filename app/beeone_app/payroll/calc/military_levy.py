# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""A6 «Військовий збір»: base, rate and amount of the military levy of an employee (ZAR-059).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А6). Counted by the cumulative total of the month:
levy_month = round(max(base_month, 0) × rate / 100, 2); the row gets levy_month minus what is already withheld.
"""

import frappe
from decimal import Decimal

from beeone_app.payroll.calc.month_totals import posted_month_totals
from beeone_app.payroll.calc.pit import document_taxable, money
from beeone_app.payroll.hr_rates import manual_rate
from beeone_app.payroll.rates import rate_for_month

KIND = "military_levy"


def calc_military_levy(doc, employee):
    """{"base_amount", "rate_percent", "amount"} of the employee for the document, or None without taxable rows."""
    base = document_taxable(doc, employee)
    if base is None:
        return None
    period = frappe.utils.getdate(doc.pay_period)
    rate = manual_rate(employee, KIND, period)
    if rate is None:
        rate = rate_for_month(KIND, period.year, period.month)["rate"]
    posted = posted_month_totals(
        doc.organization, employee, period, exclude_document=None if doc.is_new() else doc.name
    )
    month_base = max(posted["taxable"] + base, Decimal(0))
    amount = money(month_base * rate / 100) - posted["military_levy"]
    return {"base_amount": money(base), "rate_percent": rate, "amount": money(amount)}
