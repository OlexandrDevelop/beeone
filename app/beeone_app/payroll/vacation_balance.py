# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The annual vacation days of an employee (T-2560): earned, used, compensated, the balance; the compensation of the
unused days at a dismissal.

Source of truth: docs/зарплата/залишки-відпусток.md (А1–А6), кадрове-переміщення.md («Компенсація при звільненні»).
"""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import add_years, getdate

from beeone_app.payroll import absences

DEFAULT_DAYS = 24
YEAR_DAYS = Decimal(365)
HUNDREDTH = Decimal("0.01")
ANNUAL = "annual_main"
# the days of these vacations are not days of the working year for the annual vacation (ЗУ «Про відпустки», ст. 9)
NOT_COUNTED = ("childcare",)
# T-2829: an unpaid vacation by agreement (ст. 26, also the one of the martial law) counts up to 15 days a working year;
# the unpaid vacation of ст. 25 (`unpaid_statutory`) counts whole
UNPAID_BY_AGREEMENT = "unpaid"
UNPAID_COUNTED_DAYS = 15
COMPENSATION, SEVERANCE = "vacation_comp", "severance_pay"


def days_per_year(employee):
    """А1: the days of the employee, else of its position, else 24."""
    days, position = frappe.db.get_value("Employee", employee, ["annual_vacation_days", "position"]) or (None, None)
    if not days and position:
        days = frappe.db.get_value("Position", position, "annual_vacation_days")
    return int(days or DEFAULT_DAYS)


def _start(employee):
    """А2: (the day the days are counted from, the balance on that day)."""
    values = frappe.db.get_value(
        "Employee", employee, ["vacation_opening_date", "vacation_opening_days", "hire_date"], as_dict=True
    ) or {}
    if values.get("vacation_opening_date"):
        return getdate(values["vacation_opening_date"]), Decimal(str(values.get("vacation_opening_days") or 0))
    from beeone_app.payroll.employee_history import history

    first = next((getdate(r["period"]) for r in history(employee) if r["is_working"]), None)
    return first or (getdate(values["hire_date"]) if values.get("hire_date") else None), Decimal(0)


def _vacations(employee, kinds, start, end):
    return frappe.get_all(
        "Vacation",
        filters={"docstatus": 1, "employee": employee, "vacation_kind": ["in", kinds], "date_from": ["<=", end], "date_to": [">=", start]},
        fields=["date_from", "date_to"],
        limit_page_length=0,
    )


def _days(rows, start, end):
    return sum(
        max((min(getdate(r.date_to), end) - max(getdate(r.date_from), start)).days + 1, 0) for r in rows
    )


def _hire_date(employee):
    from beeone_app.payroll.employee_history import history

    first = next((getdate(r["period"]) for r in history(employee) if r["is_working"]), None)
    hire = frappe.db.get_value("Employee", employee, "hire_date")
    return first or (getdate(hire) if hire else None)


def unpaid_not_counted(employee, start, on_date):
    """Days of the unpaid vacations by agreement (ст. 26) over 15 in each working year (from the hire date) within the dates
    (ЗУ «Про відпустки», ст. 9)."""
    rows = _vacations(employee, [UNPAID_BY_AGREEMENT], getdate("1900-01-01"), on_date)
    if not rows:
        return 0
    year_start = _hire_date(employee) or start
    excess = 0
    while year_start <= on_date:
        year_end = add_years(year_start, 1) - timedelta(days=1)
        whole = _days(rows, year_start, min(year_end, on_date))
        within = _days(rows, max(year_start, start), min(year_end, on_date)) if year_end >= start else 0
        excess += min(within, max(whole - UNPAID_COUNTED_DAYS, 0))
        year_start = add_years(year_start, 1)
    return excess


def balance(employee, on_date, exclude_dismissal=None):
    """{days_per_year, earned, used, compensated, balance} on the date (А3–А6)."""
    on_date = getdate(on_date)
    per_year = days_per_year(employee)
    start, opening = _start(employee)
    result = {"days_per_year": per_year, "earned": 0.0, "used": 0.0, "compensated": 0.0, "balance": 0.0}
    if not start or start > on_date:
        result["earned"] = result["balance"] = float(opening)
        return result
    worked = len(absences.employment_days(employee, start, on_date))
    worked -= _days(_vacations(employee, NOT_COUNTED, start, on_date), start, on_date)
    worked -= unpaid_not_counted(employee, start, on_date)
    earned = opening + (Decimal(per_year) * Decimal(max(worked, 0)) / YEAR_DAYS)
    used = _days(_vacations(employee, [ANNUAL], start, on_date), start, on_date)
    filters = {"docstatus": 1, "operation_kind": "dismissal"}
    if exclude_dismissal:
        filters["name"] = ["!=", exclude_dismissal]
    orders = frappe.get_all("Hire Transfer Dismissal", filters=filters, pluck="name", limit_page_length=0)
    compensated = Decimal(0)
    if orders:
        rows = frappe.get_all(
            "Hire Transfer Dismissal Employee",
            filters={"parent": ["in", orders], "parenttype": "Hire Transfer Dismissal", "employee": employee,
                     "effective_date": ["between", [start, on_date]]},
            pluck="compensation_days",
            limit_page_length=0,
        )
        compensated = sum((Decimal(str(d or 0)) for d in rows), Decimal(0))
    earned = earned.quantize(HUNDREDTH, ROUND_HALF_UP)
    result.update(
        earned=float(earned),
        used=float(used),
        compensated=float(compensated),
        balance=float(earned - used - compensated),
    )
    return result


def compensation(organization, employee, dismissal_date, days):
    """(average daily pay, amount) of `days` unused days at the dismissal (відпустка.md, А2–А5: 12 months before the
    month of the dismissal)."""
    stub = frappe._dict(organization=organization, employee=employee, date_from=dismissal_date, earnings=[])
    rows = absences.earnings_rows(stub)
    total = sum((r["counted"] for r in rows), Decimal(0))
    count = sum(r["days"] for r in rows)
    average = (total / count).quantize(HUNDREDTH, ROUND_HALF_UP) if count else Decimal(0)
    amount = (average * Decimal(str(days or 0))).quantize(HUNDREDTH, ROUND_HALF_UP)
    return float(average), float(amount)


def fill_dismissal(doc):
    """Rows of a dismissal: the compensation days (the balance on the date, unless changed), the average, the amount."""
    if doc.get("operation_kind") != "dismissal":
        return
    for row in doc.get("employees") or []:
        if not row.get("employee"):
            continue
        date = getdate(row.get("effective_date") or doc.posting_date)
        if row.get("compensation_days") in (None, ""):
            row.compensation_days = max(balance(row.employee, date, exclude_dismissal=doc.name)["balance"], 0)
        days = Decimal(str(row.compensation_days or 0))
        if days > 0:
            row.compensation_average, row.compensation_amount = compensation(doc.organization, row.employee, date, days)
        else:
            row.compensation_average = row.compensation_amount = 0


def dismissal_rows(organization, employee, pay_period):
    """Rows for the Payroll Accrual of the month: the compensation and the severance pay of the posted dismissals."""
    from frappe.utils import get_first_day, get_last_day

    first = get_first_day(getdate(pay_period))
    rows = frappe.db.sql(
        """select coalesce(sum(r.compensation_amount), 0), coalesce(sum(r.compensation_days), 0), coalesce(sum(r.severance_amount), 0)
        from `tabHire Transfer Dismissal` d
        join `tabHire Transfer Dismissal Employee` r on r.parent = d.name and r.parenttype = 'Hire Transfer Dismissal'
        where d.docstatus = 1 and d.operation_kind = 'dismissal' and d.organization = %s and r.employee = %s
          and r.effective_date between %s and %s""",
        (organization, employee, first, get_last_day(first)),
    )
    amount, days, severance = rows[0] if rows else (0, 0, 0)
    out = []
    if amount:
        out.append({"earning_kind": COMPENSATION, "qty": float(days), "amount": float(amount)})
    if severance:
        out.append({"earning_kind": SEVERANCE, "qty": 0, "amount": float(severance)})
    return out
