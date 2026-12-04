# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Slices of the register Planned Earnings (ZAR-036): latest records on a date, salary on a date and history."""

import calendar
from datetime import date
from decimal import Decimal

import frappe
from frappe import _

DOCTYPE = "Planned Earnings"
FIELDS = ["earning_kind", "amount", "percent", "period", "is_active", "cost_department", "business_line", "income_expense_item", "basis_document"]


def planned_on(employee, on_date):
    """Latest record of each kind of the employee not after the date; only the active ones, newest period wins."""
    rows = frappe.get_all(
        DOCTYPE,
        filters={"employee": employee, "period": ("<=", on_date)},
        fields=FIELDS,
        order_by="period asc",
        limit_page_length=0,
    )
    latest = {row["earning_kind"]: row for row in rows}
    return [row for row in latest.values() if row["is_active"]]


def plan_day(employee, period):
    """The day the plan of a pay month is read on: its last day, or the dismissal date in that month (a dismissal
    stops the planned earnings from the next day, the days before it are paid by the plan)."""
    from frappe.utils import get_first_day, get_last_day, getdate

    start, end = get_first_day(period), get_last_day(period)
    # the HR record «does not work» of the month (the current fields of the employee know only a past dismissal)
    dismissal = frappe.get_all(
        "Employee History",
        filters={"employee": employee, "is_working": 0, "period": ["between", [start, end]]},
        pluck="period", order_by="period desc", limit_page_length=1,
    )
    return getdate(dismissal[0]) if dismissal else end


def current_salary(employee, on_date):
    """Amount of the active record of a «salary» kind on the date; 0 when there is none."""
    salary_kinds = set(frappe.get_all("Earning Deduction Kind", filters={"calc_method": "salary"}, pluck="name"))
    total = Decimal(0)
    for row in planned_on(employee, on_date):
        if row["earning_kind"] in salary_kinds:
            total += Decimal(str(row["amount"] or 0))
    return total


def has_planned(employee, year, month):
    """True when the employee has an active record at the end of the month."""
    last_day = date(int(year), int(month), calendar.monthrange(int(year), int(month))[1])
    return bool(planned_on(employee, last_day))


def salary_history(employee):
    """Salary records (period, amount) in ascending order of dates."""
    salary_kinds = frappe.get_all("Earning Deduction Kind", filters={"calc_method": "salary"}, pluck="name")
    if not salary_kinds:
        return []
    rows = frappe.get_all(
        DOCTYPE,
        filters={"employee": employee, "earning_kind": ("in", salary_kinds)},
        fields=["period", "amount"],
        order_by="period asc",
        limit_page_length=0,
    )
    return [{"period": row["period"], "amount": Decimal(str(row["amount"] or 0))} for row in rows]


def warning_text(employee):
    title = frappe.db.get_value("Employee", employee, "title") or employee
    return _("Для співробітника „{0}“ немає планових нарахувань").format(title)


@frappe.whitelist()
def employee_earnings(employee):
    """The block «Оклад і нарахування» of the Employee form (T-2558, співробітники.md «Форми»): the planned earnings in
    force today and the history of the records with their basis documents. The amounts need «Бачити розцінки»."""
    from frappe.utils import getdate

    from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import can_see_rates

    frappe.has_permission("Employee", "read", employee, throw=True)
    rates = can_see_rates()
    titles = dict(frappe.get_all("Earning Deduction Kind", fields=["name", "title"], as_list=True))

    def shown(row):
        return {
            "period": row["period"],
            "kind": titles.get(row["earning_kind"]) or row["earning_kind"],
            "amount": row["amount"] if rates else None,
            "percent": row["percent"] if rates else None,
            "is_active": row["is_active"],
            "basis_document": row.get("basis_document"),
        }

    history = frappe.get_all(
        DOCTYPE, filters={"employee": employee}, fields=FIELDS, order_by="period desc, earning_kind",
        limit_page_length=0,
    )
    return {"current": [shown(r) for r in planned_on(employee, getdate())], "history": [shown(r) for r in history], "rates": rates}
