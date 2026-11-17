# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Slices of the register Planned Earnings (ZAR-036): latest records on a date, salary on a date and history."""

import calendar
from datetime import date
from decimal import Decimal

import frappe
from frappe import _

DOCTYPE = "Planned Earnings"
FIELDS = ["earning_kind", "amount", "percent", "period", "is_active", "cost_department", "business_line", "income_expense_item"]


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
