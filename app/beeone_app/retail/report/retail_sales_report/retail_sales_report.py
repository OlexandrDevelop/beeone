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
    from beeone_app.company.settings import get_setting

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


REPORT = "Retail Sales Report"
NO_GROUPING = "none"
FIELD_LEVELS = ("organization", "pos_register", "shift")
SUMS = ("receipts_count", "amount", "returns_count", "returns_amount", "net_amount")


def get_report_structure(filters=None):
    """The tab «Структура»: the report is one summary row («No Grouping», the default); the levels organization,
    POS register, shift, day and month split it into groups. Resources: the receipts over the sold amount, the
    returns over the returned amount."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[
            ("organization", "Organization"), ("pos_register", "POS Register"), ("shift", "POS Shift"),
            ("day", "Day"), ("month", "Month"), (NO_GROUPING, "No Grouping"),
        ],
        default=[NO_GROUPING],
        resources=[
            ("sales", "Receipts", ("receipts_count", "Receipts"), ("amount", "Sold Amount")),
            ("returns", "Returns Count", ("returns_count", "Returns Count"), ("returns_amount", "Returns Amount")),
        ],
    )


def _level_value(row, level):
    if level == "day":
        return str(getdate(row.posting_date)) if row.get("posting_date") else None
    if level == "month":
        return getdate(row.posting_date).strftime("%Y-%m") if row.get("posting_date") else None
    return row.get(level)


def _grouped_rows(levels, where, vals):
    """The receipts and the returns by the levels of the tab «Структура»: groups with the sums, the deepest level
    as the rows."""
    from beeone_app.administration.report import report_structure

    fields = [f for f in FIELD_LEVELS if f in levels] + (["posting_date"] if {"day", "month"} & set(levels) else [])
    select = "".join(f"{f}, " for f in fields)
    group_by = f"GROUP BY {', '.join(fields)}" if fields else ""
    merged = {}
    for doctype, count_key, amount_key in (("POS Receipt", "receipts_count", "amount"),
                                           ("POS Return", "returns_count", "returns_amount")):
        for row in frappe.db.sql(f"""
            SELECT {select}COUNT(name) as count, COALESCE(SUM(document_amount), 0) as amount
            FROM `tab{doctype}`
            {where}
            {group_by}
        """, vals, as_dict=True):
            key = tuple(_level_value(row, level) for level in levels)
            item = merged.setdefault(key, {**dict(zip(levels, key)), **{f: 0 for f in SUMS}})
            item[count_key] += int(row.count or 0)
            item[amount_key] += float(row.amount or 0.0)
    label = report_structure.labeller(doctypes={"organization": "Organization", "pos_register": "POS Register"})
    rows = []
    for item in merged.values():
        item["net_amount"] = round(item["amount"] - item["returns_amount"], 2)
        item["group"] = label(levels[-1], item[levels[-1]])
        rows.append(item)
    rows.sort(key=lambda r: tuple((r[level] is None, str(r[level] or "")) for level in levels))
    return report_structure.group_rows(rows, levels[:-1], SUMS, label=label, precision={
        "receipts_count": 0, "returns_count": 0})


def execute(filters=None):
    """Return columns and summary row for retail sales and returns; the levels of the tab «Структура» split it
    into groups."""
    import frappe

    from beeone_app.administration.report import report_structure

    filters = frappe._dict(filters or {})
    structure = get_report_structure(filters)
    user_settings = report_structure.settings(REPORT)
    levels = [level for level in report_structure.chosen_levels(structure, user_settings) or [] if level != NO_GROUPING]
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
    if levels:
        rows = _grouped_rows(levels, where, vals)
        columns = report_structure.with_group_column(get_columns())
        return report_structure.stack(columns, rows, structure, user_settings)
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
        return report_structure.stack(get_columns(), [], structure, user_settings)

    row = {
        "receipts_count": receipts_count,
        "amount": amount,
        "returns_count": returns_count,
        "returns_amount": returns_amount,
        "net_amount": round(amount - returns_amount, 2),
    }
    return report_structure.stack(get_columns(), [row], structure, user_settings)
