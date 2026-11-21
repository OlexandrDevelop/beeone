"""ZAK-011 report structure: Supplier Orders Analysis.

Data selection, grouping and totals belong to the behavior tasks;
this module defines the shared filter and column contract only.
"""

from copy import deepcopy


FILTERS = [
    {
        "fieldname": "date_from",
        "label": "Period From",
        "fieldtype": "Date",
        "reqd": 1
    },
    {
        "fieldname": "date_to",
        "label": "Period To",
        "fieldtype": "Date",
        "reqd": 1
    },
    {
        "fieldname": "organization",
        "label": "Organization",
        "fieldtype": "Link",
        "options": "Organization"
    },
    {
        "fieldname": "counterparty",
        "label": "Supplier",
        "fieldtype": "MultiSelectList",
        "options": "Counterparty"
    },
    {
        "fieldname": "responsible",
        "label": "Responsible",
        "fieldtype": "Link",
        "options": "Employee"
    },
    {
        "fieldname": "order_state",
        "label": "State",
        "fieldtype": "MultiSelectList",
        "options": "Supplier Order State"
    },
    {
        "fieldname": "state_group",
        "label": "State Group",
        "fieldtype": "Select",
        "options": "\nopen\nin_progress\ncompleted\ncanceled"
    },
    {
        "fieldname": "item",
        "label": "Item",
        "fieldtype": "Link",
        "options": "Item"
    },
    {
        "fieldname": "receipt_warehouse",
        "label": "Receipt Warehouse",
        "fieldtype": "Link",
        "options": "Business Unit"
    },
    {
        "fieldname": "only_overdue",
        "label": "Only Overdue",
        "fieldtype": "Check",
        "default": 0
    },
    {
        "fieldname": "display_currency",
        "label": "Display Currency",
        "fieldtype": "Link",
        "options": "Currency"
    }
]

COLUMNS = [
    {
        "fieldname": "order",
        "label": "Order",
        "fieldtype": "Link",
        "options": "Supplier Order",
        "width": 160
    },
    {
        "fieldname": "order_state",
        "label": "State",
        "fieldtype": "Link",
        "options": "Supplier Order State",
        "width": 140
    },
    {
        "fieldname": "order_amount",
        "label": "Order Amount",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "ordered_qty",
        "label": "Ordered Qty",
        "fieldtype": "Float",
        "width": 110,
        "precision": 3
    },
    {
        "fieldname": "received_qty",
        "label": "Received Qty",
        "fieldtype": "Float",
        "width": 110,
        "precision": 3
    },
    {
        "fieldname": "unreceived_qty",
        "label": "Remaining To Receive",
        "fieldtype": "Float",
        "width": 130,
        "precision": 3
    },
    {
        "fieldname": "received_percent",
        "label": "Received, %",
        "fieldtype": "Percent",
        "width": 100
    },
    {
        "fieldname": "received_amount",
        "label": "Received Amount",
        "fieldtype": "Currency",
        "width": 130
    },
    {
        "fieldname": "paid_amount",
        "label": "Paid",
        "fieldtype": "Currency",
        "width": 120
    },
    {
        "fieldname": "paid_percent",
        "label": "Paid, %",
        "fieldtype": "Percent",
        "width": 90
    },
    {
        "fieldname": "unpaid_amount",
        "label": "To Pay",
        "fieldtype": "Currency",
        "width": 120
    },
    {
        "fieldname": "expected_date",
        "label": "Expected Date",
        "fieldtype": "Date",
        "width": 110
    },
    {
        "fieldname": "overdue_days",
        "label": "Overdue Days",
        "fieldtype": "Int",
        "width": 100
    }
]


import frappe
from frappe.utils import flt, getdate, nowdate


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Analysis of supplier orders (docs/закупівлі/звіт-аналіз-замовлень-постачальникам.md)."""
    filters = frappe._dict(filters or {})
    columns = get_columns()
    if not (filters.get("date_from") and filters.get("date_to")):
        return columns, []
    start, end = getdate(filters.date_from), getdate(filters.date_to or nowdate())

    conditions = ["docstatus = 1", "posting_date >= %(start)s and posting_date <= %(end)s"]
    values = {"start": start, "end": end}

    for name in ("organization", "responsible", "receipt_warehouse"):
        if filters.get(name):
            conditions.append(f"{name} = %(f_{name})s")
            values[f"f_{name}"] = filters[name]

    for name in ("counterparty", "order_state"):
        if filters.get(name):
            val = filters[name]
            if isinstance(val, (list, tuple)):
                conditions.append(f"{name} in %(f_{name})s")
            else:
                conditions.append(f"{name} = %(f_{name})s")
            values[f"f_{name}"] = val

    orders = frappe.db.sql(
        f"""select name, order_state, document_amount, receipt_date, counterparty
            from `tabSupplier Order`
            where {" and ".join(conditions)}
            order by posting_date asc, name asc""",
        values,
        as_dict=True,
    )

    if not orders:
        return columns, []

    order_names = [o.name for o in orders]

    ordered_qtys = {}
    for row in frappe.db.sql(
        """select parent, sum(qty) as qty
           from `tabSupplier Order Item`
           where parent in %(names)s
           group by parent""",
        {"names": order_names},
        as_dict=True,
    ):
        ordered_qtys[row.parent] = flt(row.qty)

    reg_balances = {}
    for row in frappe.db.sql(
        """select supplier_order, sum(qty) as qty
           from `tabSupplier Orders Register`
           where supplier_order in %(names)s
           group by supplier_order""",
        {"names": order_names},
        as_dict=True,
    ):
        reg_balances[row.supplier_order] = flt(row.qty)

    rows = []
    for o in orders:
        ordered = ordered_qtys.get(o.name, 0.0)
        unreceived = max(0.0, reg_balances.get(o.name, ordered))
        received = max(0.0, ordered - unreceived)
        rec_percent = round((received / ordered * 100), 1) if ordered else 0.0

        order_amt = flt(o.document_amount)
        rec_amt = round(order_amt * (received / ordered), 2) if ordered else 0.0

        exp_date = o.receipt_date
        overdue_days = 0
        if exp_date and unreceived > 0:
            diff = (end - getdate(exp_date)).days
            if diff > 0:
                overdue_days = diff

        if int(filters.get("only_overdue") or 0) and overdue_days <= 0:
            continue

        rows.append({
            "order": o.name,
            "order_state": o.order_state,
            "order_amount": order_amt,
            "ordered_qty": ordered,
            "received_qty": received,
            "unreceived_qty": unreceived,
            "received_percent": rec_percent,
            "received_amount": rec_amt,
            "paid_amount": 0.0,
            "paid_percent": 0.0,
            "unpaid_amount": order_amt,
            "expected_date": exp_date,
            "overdue_days": overdue_days,
        })

    return columns, rows
