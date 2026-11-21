"""Script Report «Retail Sales Report» (ROZ-010): skeleton with parameters and rights; columns, grouping and variants ROZ-190..193."""

import frappe
from frappe import _
from frappe.utils import get_first_day, getdate, nowdate

REPORT_ROLES = ("Керівник", "Бухгалтер", "Касир")


def default_dates(today=None):
    """date_from = first day of the month, date_to = today."""
    today = getdate(today or nowdate())
    return str(get_first_day(today)), str(today)


def default_organization():
    """The main organization of the user (User Default), else the default organization setting."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from hivefirm.company.settings import get_setting

    return get_setting("default_organization")


def get_columns():
    """Columns for the Retail Sales Report."""
    return [
        {"fieldname": "receipts_count", "label": "Receipts", "fieldtype": "Int", "width": 100},
        {"fieldname": "amount", "label": "Sold Amount", "fieldtype": "Currency", "precision": 2, "width": 140},
        {"fieldname": "returns_count", "label": "Returns Count", "fieldtype": "Int", "width": 100},
        {"fieldname": "returns_amount", "label": "Returns Amount", "fieldtype": "Currency", "precision": 2, "width": 140},
        {"fieldname": "net_amount", "label": "Net Amount", "fieldtype": "Currency", "precision": 2, "width": 140},
    ]


def execute(filters=None):
    """Return columns and summary row for retail sales and returns."""
    import frappe

    filters = frappe._dict(filters or {})
    conds = ["docstatus = 1"]
    vals = {}

    if filters.get("organization"):
        conds.append("organization = %(organization)s")
        vals["organization"] = filters.organization
    if filters.get("pos_register"):
        conds.append("pos_register = %(pos_register)s")
        vals["pos_register"] = filters.pos_register
    if filters.get("shift"):
        conds.append("shift = %(shift)s")
        vals["shift"] = filters.shift
    if filters.get("date_from"):
        conds.append("posting_date >= %(date_from)s")
        vals["date_from"] = filters.date_from
    if filters.get("date_to"):
        conds.append("posting_date <= %(date_to)s")
        vals["date_to"] = filters.date_to

    where = f"WHERE {' AND '.join(conds)}"
    sales_res = frappe.db.sql(f"""
        SELECT COUNT(name) as count, COALESCE(SUM(document_amount), 0) as amount
        FROM `tabPOS Receipt`
        {where}
    """, vals, as_dict=True)

    returns_res = frappe.db.sql(f"""
        SELECT COUNT(name) as count, COALESCE(SUM(document_amount), 0) as amount
        FROM `tabPOS Return`
        {where}
    """, vals, as_dict=True)

    receipts_count = int(sales_res[0].count or 0) if sales_res else 0
    amount = float(sales_res[0].amount or 0.0) if sales_res else 0.0
    returns_count = int(returns_res[0].count or 0) if returns_res else 0
    returns_amount = float(returns_res[0].amount or 0.0) if returns_res else 0.0

    if receipts_count == 0 and returns_count == 0:
        return get_columns(), []

    row = {
        "receipts_count": receipts_count,
        "amount": amount,
        "returns_count": returns_count,
        "returns_amount": returns_amount,
        "net_amount": round(amount - returns_amount, 2),
    }
    return get_columns(), [row]
