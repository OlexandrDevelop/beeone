"""PRD-177: standard variants of the report «Аналіз замовлень покупців».

Source of truth: docs/продажі/звіт-аналіз-замовлень.md (section «Варіанти звіту»).
"""

import frappe
from frappe.utils import flt

from beeone_app.sales.report.customer_orders_analysis import filters as order_filters
from beeone_app.sales.report.customer_orders_analysis import metrics as order_metrics

ALL_ORDERS = "Усі замовлення"
UNSHIPPED = "Невідвантажені"
UNPAID = "Неоплачені"
OVERDUE = "Прострочені"
BY_MANAGERS = "Виконання по менеджерах"

# name -> grouping (dimensions), filters of the parameters, `where` = condition on the indicators of an order
VARIANTS = {
    ALL_ORDERS: {"grouping": ["counterparty"], "filters": {"state_groups": list(order_filters.DEFAULT_STATE_GROUPS)}},
    UNSHIPPED: {"grouping": ["counterparty"], "filters": {}, "where": ("unshipped_qty", "> 0")},
    UNPAID: {"grouping": ["counterparty"], "filters": {}, "where": ("unpaid_amount", "> 0")},
    OVERDUE: {"grouping": ["responsible"], "filters": {"only_overdue": 1}},
    BY_MANAGERS: {"grouping": ["responsible"], "filters": {}, "groups_only": True},
}


def variant_names() -> list:
    return list(VARIANTS)


def get_variant(name) -> dict:
    if name not in VARIANTS:
        frappe.throw(f"Невідомий варіант звіту «{name}»")
    return VARIANTS[name]


def variant_filters(name, filters=None) -> dict:
    """Parameters of the report with the variant's selections applied (the period stays the user's)."""
    params = dict(filters or {})
    params.update({k: v for k, v in get_variant(name)["filters"].items() if k != "state_groups"})
    return params


def _passes(variant, row) -> bool:
    where = variant.get("where")
    return not where or flt(row.get(where[0]), 3) > 0


def run_variant(name, filters=None, today=None) -> list:
    """Rows of the variant: groups with totals and, unless `groups_only`, the order rows with indicators."""
    variant = get_variant(name)
    user = filters or {}
    params = order_filters.normalize(variant_filters(name, user))
    state_groups = variant["filters"].get("state_groups")
    if state_groups and not user.get("order_state") and not user.get("state_group"):
        params.order_state = order_filters.states_of_groups(state_groups, exclude_marked=True)
    orders = order_filters.select_orders(params)

    metrics = {}
    for order in orders:
        row = order_metrics.metrics(order, today)
        if _passes(variant, row):
            metrics[order.name] = row
    orders = [o for o in orders if o.name in metrics]

    rows, stack = [], []
    for row in order_filters.group_orders(orders, variant["grouping"]):
        if row.get("is_group"):
            del stack[row["indent"]:]
            stack.append((row, []))
            rows.append(row)
        else:
            metric = dict(metrics[row["order"]], indent=row["indent"])
            for _group, members in stack:
                members.append(metric)
            rows.append(metric)
    for group, members in stack_all(rows):
        group.update(order_metrics.group_totals(members))
    if variant.get("groups_only"):
        rows = [r for r in rows if r.get("is_group")]
    return rows


def stack_all(rows):
    """(group row, order rows under it) for every group row."""
    result, stack = [], []
    for row in rows:
        if row.get("is_group"):
            del stack[row["indent"]:]
            entry = (row, [])
            stack.append(entry)
            result.append(entry)
        else:
            for _group, members in stack:
                members.append(row)
    return result
