# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Accrual: algorithm А4, the «Відрядна» method (ZAR-054).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А4). The rows of the posted piecework orders in the state
«Виконано» dated in the month: ``qty`` = Σ row ``qty``, ``amount`` = Σ row ``amount`` of the employee.
"""

import frappe
from frappe.utils import flt

from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import month_end, month_start

ORDER = "Piecework Order"
ROW = "Piecework Order Row"


def _production_order(order):
    """The ``order`` of a piecework order when it is a production order, otherwise None."""
    if order and frappe.db.exists("Production Order", order):
        return order
    return None


def piecework_groups(employee, pay_period, organization):
    """Rows of the employee grouped by production order: [{"production_order", "qty", "amount", "orders"}, ...].

    The group without a production order (None) comes last; groups with a zero amount and quantity are dropped."""
    if not (employee and pay_period and organization):
        return []
    orders = frappe.get_all(
        ORDER,
        filters={
            "docstatus": 1,
            "state": "done",
            "organization": organization,
            "posting_date": ["between", [month_start(pay_period), month_end(pay_period)]],
        },
        fields=["name", "order"],
        order_by="posting_date asc, posting_time asc, creation asc",
        limit_page_length=0,
    )
    if not orders:
        return []
    by_name = {o.name: o for o in orders}
    position = {name: i for i, name in enumerate(by_name)}
    rows = frappe.get_all(
        ROW,
        filters={"parenttype": ORDER, "parent": ["in", list(by_name)], "employee": employee},
        fields=["parent", "qty", "amount"],
        limit_page_length=0,
    )
    groups = {}
    for row in rows:
        key = _production_order(by_name[row.parent].order)
        group = groups.setdefault(key, {"production_order": key, "qty": 0, "amount": 0, "orders": []})
        group["qty"] += flt(row.qty)
        group["amount"] += flt(row.amount)
        if row.parent not in group["orders"]:
            group["orders"].append(row.parent)
    result = []
    for key in sorted(groups, key=lambda k: (k is None, k or "")):
        group = groups[key]
        group["qty"], group["amount"] = flt(group["qty"], 3), flt(group["amount"], 2)
        group["orders"].sort(key=position.get)
        if group["qty"] or group["amount"]:
            result.append(group)
    return result


def calc_piecework(employee, pay_period, organization):
    """Pieceworked quantity and amount of the employee for the month by the posted orders in the state «done».

    Returns {"qty", "amount", "orders": [name, ...], "production_orders": {production order: amount}}; the amount of
    the orders without a production order is not in ``production_orders``."""
    groups = piecework_groups(employee, pay_period, organization)
    orders = sorted({o for g in groups for o in g["orders"]})
    return {
        "qty": flt(sum(g["qty"] for g in groups), 3),
        "amount": flt(sum(g["amount"] for g in groups), 2),
        "orders": orders,
        "production_orders": {g["production_order"]: g["amount"] for g in groups if g["production_order"]},
    }
