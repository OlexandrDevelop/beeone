# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""A7 «ЄСВ»: base, rate and amount of the employer contribution of an employee (ZAR-060).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А7). The contribution is counted by the cumulative total of
the month from the effective base: min(max_base, max(base_month, min_base)); min_base applies only to an employee of
the main place who worked the whole month (T-2830: a dismissal on the last day keeps it, a vacation without pay does
not) and is not on a civil contract. ssc_month = round(base × rate / 100, 2);
the row gets ssc_month minus what is already posted.
"""

import calendar
from datetime import date
from decimal import Decimal

import frappe

from beeone_app.payroll.calc.month_totals import posted_month_totals
from beeone_app.payroll.calc.pit import money
from beeone_app.payroll.hr_rates import manual_rate
from beeone_app.payroll.rates import rate_for_month

KIND = "ssc"


def employee_rates(employee, period, kind=KIND):
    from beeone_app.payroll.insurance import disabled_month, employment_on

    period = frappe.utils.getdate(period)
    rates = dict(rate_for_month(kind, period.year, period.month))
    if kind == KIND and employment_on(employee, frappe.utils.get_last_day(period)) != "civil_contract" \
            and disabled_month(employee, period):
        rates.update(rate=Decimal("8.41"), min_base=Decimal(0))
    if rates["rate"] == Decimal("8.41"):
        rates["min_base"] = Decimal(0)
        if kind == "ssc_disabled" and not disabled_month(employee, period):
            # T-2738: вид «за осіб з інвалідністю» з кадрового наказу — лише поки є довідка
            from frappe import _

            title = frappe.db.get_value("Employee", employee, "title") or employee
            frappe.throw(_("У співробітника „{0}“ немає довідки про інвалідність на {1}: змініть вид ЄСВ переведенням")
                .format(title, period.strftime("%m.%Y")))
    manual = manual_rate(employee, kind, period)
    if manual is not None:
        rates["rate"] = manual  # the rate corrected in the HR order; the bases stay
    return rates


def document_ssc_base(doc, employee):
    """Sum of the in_ssc_base accrual rows of the employee in the document, or None when there is no such row."""
    kinds = {}
    total = Decimal(0)
    found = False
    for row in doc.get("accruals") or []:
        if row.get("employee") != employee or not row.get("earning_kind"):
            continue
        if row.earning_kind not in kinds:
            kinds[row.earning_kind] = frappe.db.get_value("Earning Deduction Kind", row.earning_kind, "in_ssc_base")
        if kinds[row.earning_kind]:
            total += Decimal(str(row.get("amount") or 0))
            found = True
    return total if found else None


def worked_whole_month_on_main(employee, year, month):
    """True when the minimum base applies (T-2830, А7): the Employee History shows the employee working on the first
    and the last day of the month with employment_type main on every record that covers the month, and the month has no
    day of a vacation without pay (unpaid, maternity, childcare) or of a maternity sick leave (ЗУ № 2464 ст. 8 ч. 5). The dismissal on the last day of the month keeps the
    month whole: the day of the dismissal is a working day (КЗпП ст. 47). A sick leave keeps the minimum base."""
    from beeone_app.payroll.absences import UNPAID_VACATIONS, _posted

    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    records = frappe.get_all(
        "Employee History",
        filters={"employee": employee, "period": ("<=", last)},
        fields=["period", "is_working", "employment_type"],
        order_by="period asc, creation asc",
    )
    before = [r for r in records if frappe.utils.getdate(r.period) <= first]
    if not before or not before[-1].is_working:
        return False
    covering = before[-1:] + [
        r for r in records
        if frappe.utils.getdate(r.period) > first and (r.is_working or frappe.utils.getdate(r.period) < last)
    ]
    if not all(r.is_working and r.employment_type == "main" for r in covering):
        return False
    if any(v.vacation_kind in UNPAID_VACATIONS for v in _posted("Vacation", employee, first, last)):
        return False
    # T-3032: the maternity leave is a Sick Leave of the kind «maternity» (the vacation of the same days is not allowed)
    return not any(v.sick_kind == "maternity" for v in _posted("Sick Leave", employee, first, last))


def vacation_ssc_shift(doc, employee, period):
    """T-2829 (нарахування-зарплати.md, А7): the vacation pay is in the ЄСВ base of the months of its days — minus the pay
    accrued in this month for the days of later months, plus the pay of the days of this month accrued earlier."""
    from beeone_app.payroll.absences import VACATION_PAY, accrued_vacation_pay, vacation_shift

    exclude = None if doc.is_new() else doc.name
    in_document = sum((Decimal(str(r.get("amount") or 0)) for r in doc.get("accruals") or []
                       if r.get("employee") == employee and r.get("earning_kind") == VACATION_PAY), Decimal(0))
    accrued = accrued_vacation_pay(doc.organization, employee, period, exclude) + in_document
    deferred, carried = vacation_shift(doc.organization, employee, period, accrued=accrued, exclude=exclude)
    return carried - deferred


def calc_ssc(doc, employee, kind=KIND):
    """{"base_amount", "rate_percent", "amount", "effective_base_month"} for the document, or None without base rows.

    `kind` is the contribution kind whose rates are used (a preferential tariff is a separate kind)."""
    base = document_ssc_base(doc, employee)
    if base is None:
        return None
    period = frappe.utils.getdate(doc.pay_period)
    rates = employee_rates(employee, period, kind)
    posted = posted_month_totals(
        doc.organization, employee, period, exclude_document=None if doc.is_new() else doc.name
    )
    effective = posted["ssc_base"] + base + vacation_ssc_shift(doc, employee, period)
    if rates["min_base"] and worked_whole_month_on_main(employee, period.year, period.month):
        effective = max(effective, rates["min_base"])
    if rates["max_base"]:
        effective = min(effective, rates["max_base"])
    amount = money(effective * rates["rate"] / 100) - posted["ssc"]
    return {
        "base_amount": money(max(effective - posted["ssc_base_effective"], Decimal(0))),
        "rate_percent": rates["rate"],
        "amount": money(amount),
        "effective_base_month": money(effective),
    }
