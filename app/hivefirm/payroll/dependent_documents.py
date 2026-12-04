# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posted documents that rely on an employee's personnel data (ZAR-026).

The registry lists (DocType, child table, employee field, date field); subsystems append their own entries.
An empty table means both fields are on the document itself; otherwise they are columns of that child table,
unless the date field is only on the parent (then the parent's date is used).
"""

from datetime import timedelta

import frappe
from frappe.utils import add_months, get_first_day, get_last_day, getdate

# (doctype, child table or None, employee field, date field); the date field is looked up in the child table first
DEPENDENT_SOURCES: list[tuple[str, str | None, str, str]] = [
    ("Payroll Accrual", "accruals", "employee", "pay_period"),
    ("Timesheet", "days", "employee", "work_date"),
    ("Piecework Order", "works", "employee", "posting_date"),
    ("Time Sheet Entry", None, "employee", "posting_date"),
]

# ZAR-076: the date of these documents is the END of the month kept in the field (the pay period is its first day)
MONTH_END_FIELDS = {("Payroll Accrual", "pay_period")}


def _child_doctype(doctype, table):
    return frappe.get_meta(doctype).get_field(table).options


def documents_after(employee, date, before=None) -> list[tuple[str, str]]:
    """Posted (DocType, name) pairs that contain the employee on or after `date` (and before `before` when given)."""
    found = []
    date = getdate(date)
    for doctype, table, employee_field, date_field in DEPENDENT_SOURCES:
        if not frappe.db.exists("DocType", doctype):
            continue
        if table:
            child = _child_doctype(doctype, table)
            child_meta = frappe.get_meta(child)
            date_in_child = child_meta.has_field(date_field)
            conditions = {employee_field: employee}
            month_end = (doctype, date_field) in MONTH_END_FIELDS
            if date_in_child:
                conditions[date_field] = _range(date, before, month_end)
            parents = frappe.get_all(
                child,
                filters={**conditions, "parenttype": doctype, "parentfield": table},
                pluck="parent",
                ignore_permissions=True,
            )
            if not parents:
                continue
            filters = {"name": ["in", list(set(parents))], "docstatus": 1}
            if not date_in_child:
                filters[date_field] = _range(date, before, month_end)
        else:
            filters = {
                employee_field: employee,
                "docstatus": 1,
                date_field: _range(date, before, (doctype, date_field) in MONTH_END_FIELDS),
            }
        for name in frappe.get_all(doctype, filters=filters, pluck="name", ignore_permissions=True):
            found.append((doctype, name))
    return list(dict.fromkeys(found))


def _range(date, before, month_end=False):
    """Filter for a date field; with `month_end` the field holds the first day of a month whose last day is the date."""
    if month_end:
        first = get_first_day(date)
        if not before:
            return [">=", first]
        last = getdate(before) - timedelta(days=1)
        # the month counts only when it ends before `before`
        top = get_first_day(last) if get_last_day(last) == last else get_first_day(add_months(get_first_day(last), -1))
        return ["between", [first, top]]
    if before:
        return ["between", [date, getdate(before) - timedelta(days=1)]]
    return [">=", date]
