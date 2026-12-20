# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""A5 «ПДФО»: base, rate and amount of the personal income tax of an employee (ZAR-057).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А5). The tax is counted by the cumulative total of the
month: pit_month = round(max(base_month − psp, 0) × rate / 100, 2); the row gets pit_month minus what is already
withheld. The PSP (ZAR-058) is taken once per month by the PSP application of the individual (T-2830: category 100/150/200 %
and the children), when the employment type at the end of the month is main and base_month (before the reduction) does not
exceed the income limit (× the children for the children categories).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

import calendar
from datetime import date

from beeone_app.payroll.calc.month_totals import posted_month_totals
from beeone_app.payroll.calc.tax_params import psp_params
from beeone_app.payroll.hr_rates import manual_rate
from beeone_app.payroll.rates import rate_for_month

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


# T-2830: PSP of the application category (ПКУ 169.1.1–169.1.4), % of the base PSP; the children categories are per child
PSP_PERCENT = {"base": 100, "children": 100, "increased": 150, "children_increased": 150, "maximum": 200}
CHILD_CATEGORIES = {"children": 2, "children_increased": 1}  # category: the least number of children (169.1.2, 169.1.3 «а»)


def psp_application(individual, period):
    """{"category", "children"} of the PSP application of the individual in force in the month of `period`, or None.

    The application covering a day of the month with the latest start wins. An individual without application rows but
    with `social_benefit` (the data before T-2830) has the base PSP."""
    if not individual:
        return None
    period = frappe.utils.getdate(period)
    first = period.replace(day=1)
    last = date(period.year, period.month, calendar.monthrange(period.year, period.month)[1])
    rows = frappe.get_all(
        "Individual PSP Application",
        filters={"parent": individual, "parenttype": "Individual"},
        fields=["category", "children", "valid_from", "valid_to"],
        order_by="valid_from desc",
    )
    if not rows:
        if frappe.db.get_value("Individual", individual, "social_benefit"):
            return {"category": "base", "children": 0}
        return None
    for row in rows:
        if frappe.utils.getdate(row.valid_from) <= last and (not row.valid_to or frappe.utils.getdate(row.valid_to) >= first):
            return {"category": row.category or "base", "children": int(row.children or 0)}
    return None


def validate_psp_applications(doc):
    """Individual.validate (T-2830): the children of a children category, no overlap; the flag follows the applications."""
    from frappe import _

    rows = sorted(doc.get("psp_applications") or [], key=lambda r: frappe.utils.getdate(r.valid_from))
    previous_end = None
    for row in rows:
        least = CHILD_CATEGORIES.get(row.category)
        if least and int(row.children or 0) < least:
            frappe.throw(_("Для пільги на дітей вкажіть кількість дітей (не менше {0}), рядок {1}").format(least, row.idx))
        if not least:
            row.children = 0
        start = frappe.utils.getdate(row.valid_from)
        end = frappe.utils.getdate(row.valid_to) if row.valid_to else date.max
        if end < start or (previous_end and start <= previous_end):
            frappe.throw(_("Періоди заяв на ПСП не мають перетинатися (рядок {0})").format(row.idx))
        previous_end = end
    if rows:
        doc.social_benefit = 1  # the flag means an application is received (фізичні-особи.md)


def psp_for_month(organization, employee, period, base_month):
    """PSP amount to subtract from the month base (Decimal 0 when it does not apply).

    T-2830: amount = base PSP × category % (× children for the children categories); the income limit of 169.4.1 is
    multiplied by the children for the children categories."""
    individual = frappe.db.get_value("Employee", employee, "individual")
    application = psp_application(individual, period)
    if not application:
        return Decimal(0)
    last = date(period.year, period.month, calendar.monthrange(period.year, period.month)[1])
    state = frappe.get_all(
        "Employee History",
        filters={"employee": employee, "period": ("<=", last)},
        fields=["employment_type"],
        order_by="period desc, creation desc",
        limit=1,
    )
    if not state or state[0].employment_type != "main":
        return Decimal(0)
    params = psp_params(last, organization)
    if not params:
        return Decimal(0)
    count = application["children"] if application["category"] in CHILD_CATEGORIES else 1
    if base_month > params["psp_income_limit"] * count:
        return Decimal(0)
    return money(params["psp_amount"] * PSP_PERCENT[application["category"]] / 100) * count


def calc_pit(doc, employee):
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
    base_month = posted["taxable"] + base
    # T-3041: the limit of the PSP counts the vacation pay by the months of its days (ПКУ пп. 169.4.1, абз. 3): minus the pay
    # accrued in this month for the days of later months, plus the pay of the days of this month accrued earlier
    from beeone_app.payroll.calc.ssc import vacation_ssc_shift

    limit_base = base_month + vacation_ssc_shift(doc, employee, period)
    month_base = max(base_month - psp_for_month(doc.organization, employee, period, limit_base), Decimal(0))
    amount = money(month_base * rate / 100) - posted["pit"]
    return {"base_amount": money(base), "rate_percent": rate, "amount": money(amount)}


def recalc_amount(base_amount, rate_percent):
    """Amount of a deduction row changed by hand: round(base × rate / 100, 2)."""
    return money(Decimal(str(base_amount or 0)) * Decimal(str(rate_percent or 0)) / 100)
