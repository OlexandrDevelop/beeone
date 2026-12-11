# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Average daily pay of an employee for the vacation reserve (ZAR-097, T-2829).

Source: docs/зарплата/інвентаризація-резерву-відпусток.md (ТЧ «Невикористані відпустки»). The reserve multiplies the
average by the calendar days of the unused vacation, so the average is the one of a vacation (Порядок обчислення середньої
заробітної плати, ПКМУ № 100; відпустка.md, А2–А5): the 12 calendar months before the month after the date, their pay
without the benefits, the compensation, the severance pay and the kinds «Не враховувати в середньому», the bonuses of a
period by its months, divided by the calendar days of work without the days not paid.
"""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import getdate

CENT = Decimal("0.01")


def average_daily_pay(employee, organization, on_date):
    """Σ counted pay / Σ calendar days of the vacation calculation period of a vacation starting the day after the date,
    rounded to cents; 0 without days."""
    from beeone_app.payroll import absences

    stub = frappe._dict(organization=organization, employee=employee, date_from=getdate(on_date) + timedelta(days=1), earnings=[])
    rows = absences.earnings_rows(stub)
    days = sum(row["days"] for row in rows)
    if not days:
        return Decimal(0)
    return (sum((row["counted"] for row in rows), Decimal(0)) / Decimal(days)).quantize(CENT, ROUND_HALF_UP)
