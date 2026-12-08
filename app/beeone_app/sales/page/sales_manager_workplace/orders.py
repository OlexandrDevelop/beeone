# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""PRD-186: list, problem flag, totals and the panel of the page «Робоче місце менеджера».

Source of truth: docs/продажі/робоче-місце-менеджера.md (Склад сторінки, Параметри (Лише проблемні)).
The page keeps no data: the indicators come from the report «Аналіз замовлень покупців» (PRD-176).
Orders are read with `frappe.get_list`, so the read permission (organization, User Permissions) hides the rest.
"""

from __future__ import annotations

import frappe
from frappe.utils import flt, getdate, nowdate

from beeone_app.sales.report.customer_orders_analysis import metrics as analysis
from beeone_app.sales.report.customer_orders_analysis.filters import expand_counterparties, states_of_groups

ORDER = "Customer Order"
OPEN_GROUPS = ("open", "in_progress")
REASON_SHIPMENT = "Прострочено відвантаження"
REASON_PAYMENT = "Прострочено оплату"
REASON_RESERVE = "Невідвантажений резерв"
REASON_NO_RESERVE = "Немає резерву"
ORDER_FIELDS = [
    "name", "posting_date", "posting_time", "organization", "counterparty", "responsible",
    "order_state", "shipment_date", "document_amount", "currency", "operation_kind", "comment",
]


def select_orders(filters: dict) -> list:
    """Posted orders by the normalized parameters, newest first."""
    states = list(filters.get("order_state") or [])
    if filters.get("state_group"):
        states = states_of_groups(filters["state_group"], exclude_marked=True)
    conditions = {
        "docstatus": 1,
        "posting_date": ["between", [filters["date_from"], filters["date_to"]]],
        "order_state": ["in", states or [""]],
    }
    if filters.get("responsible"):
        conditions["responsible"] = filters["responsible"]
    if filters.get("counterparty"):
        conditions["counterparty"] = ["in", expand_counterparties(filters["counterparty"]) or [""]]
    if filters.get("operation_kind"):
        conditions["operation_kind"] = filters["operation_kind"]
    return frappe.get_list(
        ORDER,
        filters=conditions,
        fields=ORDER_FIELDS,
        order_by="posting_date desc, posting_time desc, name desc",
        limit_page_length=0,
    )


def _reserves(names) -> tuple[dict, set]:
    """(reserve by order, orders with a stock row without a reserve)."""
    total: dict = {}
    without: set = set()
    if not names:
        return total, without
    rows = frappe.get_all(
        "Customer Order Inventory",
        # «Товари» only: the services (`services`, T-2755) are never reserved
        filters={"parenttype": ORDER, "parentfield": "inventory", "parent": ["in", names]},
        fields=["parent", "reserve"],
        limit_page_length=0,
    )
    for row in rows:
        total[row.parent] = total.get(row.parent, 0.0) + flt(row.reserve)
        if not flt(row.reserve):
            without.add(row.parent)
    return total, without


def _overdue_payments(names, today) -> set:
    """Orders with a receipt of the payment calendar due before today and not paid."""
    if not names:
        return set()
    from frappe.beeone.registers.query import current_balance

    rows = (
        current_balance(
            "Payment Calendar",
            filters={"planning_document_type": ORDER, "planning_document": names, "direction": "receipt"},
            resources=["amount_currency"],
        )
        or []
    )
    unpaid: dict = {}
    for row in rows:
        if row.get("payment_date") and getdate(row.payment_date) < today:
            unpaid[row.get("planning_document")] = unpaid.get(row.get("planning_document"), 0) + flt(row.get("amount_currency"))
    return {name for name, amount in unpaid.items() if flt(amount, 2) > 0}


def _to_ship_amount(order, unshipped_qty) -> float:
    """Unshipped items at the prices of the order (amount with VAT per base unit of the item)."""
    if flt(unshipped_qty) <= 0:
        return 0.0
    from beeone_app.sales.customer_orders_balance import unshipped_by_item

    prices: dict = {}
    for row in frappe.get_all(
        "Customer Order Inventory",
        filters={"parenttype": ORDER, "parent": order.name},
        fields=["item", "item_variant", "qty", "conversion_factor", "total"],
        limit_page_length=0,
    ):
        key = (row.item, row.item_variant or None)
        qty, amount = prices.get(key, (0.0, 0.0))
        prices[key] = (qty + flt(row.qty) * (flt(row.conversion_factor) or 1), amount + flt(row.total))
    amount = 0.0
    for row in unshipped_by_item(order.organization, order.name):
        qty, total = prices.get((row["item"], row["item_variant"]), (0.0, 0.0))
        amount += flt(row["qty"]) * (total / qty if qty else 0.0)
    return flt(amount, analysis.MONEY_PRECISION)


def _titles(doctype, names, field) -> dict:
    """{name: title} of the linked records: the list shows the names, not the codes (docs/продажі/робоче-місце-менеджера.md:66)."""
    names = [n for n in dict.fromkeys(names) if n]
    if not names:
        return {}
    return {r.name: r[field] for r in frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", field])}


def build_rows(orders, today=None) -> list:
    """Rows of the list with the indicators, the problem flag and its reasons; also `_to_ship_amount`/`_overdue` for totals."""
    today = getdate(today or nowdate())
    names = [o.name for o in orders]
    reserve, without_reserve = _reserves(names)
    payment_overdue = _overdue_payments(names, today)
    counterparties = _titles("Counterparty", [o.counterparty for o in orders], "counterparty_name")
    states = _titles("Customer Order State", [o.order_state for o in orders], "title")
    rows = []
    for order in orders:
        m = analysis.metrics(order, today)
        group = analysis.state_info(order.order_state)[0]
        shipment_late = m["overdue_days"] is not None
        shipment_past = bool(order.shipment_date) and getdate(order.shipment_date) < today
        reasons = []
        if shipment_late:
            reasons.append(REASON_SHIPMENT)
        if order.name in payment_overdue:
            reasons.append(REASON_PAYMENT)
        if shipment_past and flt(reserve.get(order.name)) > 0 and flt(m["unshipped_qty"]) > 0:
            reasons.append(REASON_RESERVE)
        if order.name in without_reserve and order.operation_kind == "sale" and group in OPEN_GROUPS:
            reasons.append(REASON_NO_RESERVE)
        rows.append(
            {
                "name": order.name,
                "posting_date": order.posting_date,
                "counterparty": order.counterparty,
                "counterparty_title": counterparties.get(order.counterparty) or order.counterparty,
                "order_state": order.order_state,
                "order_state_title": states.get(order.order_state) or order.order_state,
                "state_color": m["state_color"],
                "state_group": group,
                "document_amount": flt(order.document_amount, analysis.MONEY_PRECISION),
                "currency": order.currency,
                "shipped_percent": m["shipped_percent"],
                "paid_percent": m["paid_percent"],
                "shipment_date": order.shipment_date,
                "problem": bool(reasons),
                "problem_reasons": reasons,
                "comment": order.comment,
                "unpaid_amount": m["unpaid_amount"],
                "to_ship_amount": _to_ship_amount(order, m["unshipped_qty"]),
                "overdue": shipment_late or order.name in payment_overdue,
            }
        )
    return rows


def calc_totals(rows) -> dict:
    """Totals above the list: open orders (groups open/in_progress) of the selection."""
    opened = [r for r in rows if r["state_group"] in OPEN_GROUPS]
    precision = analysis.MONEY_PRECISION
    return {
        "open_count": len(opened),
        "open_amount": flt(sum(r["document_amount"] for r in opened), precision),
        "to_ship_amount": flt(sum(r["to_ship_amount"] for r in opened), precision),
        "to_pay_amount": flt(sum(r["unpaid_amount"] for r in opened), precision),
        "overdue_count": sum(1 for r in opened if r["overdue"]),
    }


def get_orders(filters: dict) -> dict:
    """`{"orders": [...], "totals": {...}}` for the normalized parameters."""
    rows = build_rows(select_orders(filters))
    totals = calc_totals(rows)
    if filters.get("only_problem"):
        rows = [r for r in rows if r["problem"]]
    for row in rows:
        for helper in ("unpaid_amount", "to_ship_amount", "overdue", "state_group"):
            row.pop(helper, None)
    return {"orders": rows, "totals": totals}


def get_panel(name) -> dict:
    """Stock rows with the reserve and the documents made from the order (subordination structure)."""
    from frappe.beeone.subordination import get_related

    doc = frappe.get_doc(ORDER, name)
    doc.check_permission("read")
    items = _titles("Item", [r.item for r in doc.get("inventory") or []], "item_name")
    rows = [
        {
            "item": r.item,
            "item_title": items.get(r.item) or r.item,
            "item_variant": r.item_variant,
            "qty": flt(r.qty),
            "reserve": flt(r.reserve),
            "price": flt(r.price),
            "amount": flt(r.amount),
        }
        for r in doc.get("inventory") or []
        if flt(r.reserve) > 0
    ]
    related = [d for d in get_related(doc) if d.get("role") == "derived"]
    return {"name": doc.name, "rows": rows, "related": related}
