# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Accrual: behaviour of the header — creation, copy, pay period, organization, department, responsible (ZAR-048).

Source: docs/зарплата/нарахування-зарплати.md (Поведінка полів › Шапка).
"""

import frappe

from hivefirm.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Payroll Accrual"
TABLES = ("accruals", "deductions", "contributions", "employee_totals")
CONFIRM_CLEAR = "Таблиці будуть очищені"


def month_start(value):
    return frappe.utils.get_first_day(frappe.utils.getdate(value))


def month_end(value):
    return frappe.utils.get_last_day(frappe.utils.getdate(value))


def default_pay_period():
    """Up to and including the 15th the previous month, after it the current one."""
    today = frappe.utils.getdate(frappe.utils.nowdate())
    first = frappe.utils.get_first_day(today)
    return first if today.day > 15 else frappe.utils.add_months(first, -1)


def _user_organization():
    from hivefirm.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _user_employee(organization):
    filters = {"user": frappe.session.user, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    return frappe.db.get_value("Employee", filters, "name")


def _has_rows(doc):
    return any(doc.get(table) for table in TABLES)


def _clear_tables(doc):
    if _has_rows(doc):
        confirm(CONFIRM_CLEAR, key="clear_tables")
        for table in TABLES:
            doc.set(table, [])


@on_create(DOCTYPE)
def on_create_payroll_accrual(doc):
    doc.pay_period = default_pay_period()
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_organization()
    doc.department = None
    doc.responsible = _user_employee(doc.organization)
    doc.comment = None


@on_copy(DOCTYPE)
def on_copy_payroll_accrual(doc, source):
    doc.owner = None
    doc.posting_time = frappe.utils.nowtime()


@on_change(DOCTYPE, "pay_period")
def on_change_pay_period(doc, row=None):
    if not doc.get("pay_period"):
        return
    _clear_tables(doc)
    start = month_start(doc.pay_period)
    doc.pay_period = start
    posting = doc.get("posting_date")
    # the date follows the month unless it was set by hand (it is not an end of a month)
    if not posting or frappe.utils.getdate(posting) == month_end(posting):
        doc.posting_date = month_end(start)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    _clear_tables(doc)
    responsible = doc.get("responsible")
    if responsible and frappe.db.get_value("Employee", responsible, "organization") != doc.get("organization"):
        doc.responsible = None


@on_change(DOCTYPE, "department")
def on_change_department(doc, row=None):
    _clear_tables(doc)
