# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Accrual: algorithm А4, the «Відсоток з продажів» method (ZAR-055).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А4). ``qty`` = revenue without VAT of the month from the
register «Продажі» where ``responsible`` = the employee, for the posted shipments (видаткова накладна), service acts
(акт виконаних робіт) and commission agent reports; the other registrars (returns, receipts) are not counted.
``amount = round(qty × percent / 100, 2)``, half up.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import flt

from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import month_end, month_start

REGISTER = "Sales Register"
REGISTRARS = ("Sales Shipment", "Service Act", "Commission Agent Report")


def _round_half_up(value, digits=2):
    quantum = Decimal(1).scaleb(-digits)
    return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def sales_amount(employee, pay_period, organization):
    """Revenue without VAT of the employee in the month from the register «Продажі»."""
    if not (employee and pay_period and organization):
        return 0
    rows = frappe.get_all(
        REGISTER,
        filters={
            "responsible": employee,
            "organization": organization,
            "registrar_type": ["in", list(REGISTRARS)],
            "posting_date": ["between", [month_start(pay_period), month_end(pay_period)]],
        },
        fields=["amount"],
        limit_page_length=0,
    )
    return flt(sum(Decimal(str(r.amount or 0)) for r in rows), 3)


def calc_percent_amount(qty, percent):
    """``round(qty × percent / 100, 2)``, half up (the percent is taken from the plan, not stored in the row)."""
    return _round_half_up(Decimal(str(qty or 0)) * Decimal(str(percent or 0)) / 100, 2)


def calc_sales_percent(employee, percent, pay_period, organization):
    """Revenue and the percent of it for the month: {"qty", "amount"}."""
    qty = sales_amount(employee, pay_period, organization)
    return {"qty": qty, "amount": calc_percent_amount(qty, percent)}
