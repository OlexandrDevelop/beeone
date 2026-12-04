"""PRD-175: parameters and selection of orders of the report «Аналіз замовлень покупців».

Source of truth: docs/продажі/звіт-аналіз-замовлень.md (sections «Параметри і відбори», «Групування»).
"""

import frappe
from frappe.utils import flt, getdate, nowdate

from beeone_app.company.settings import get_setting, is_enabled

ORDER = "Customer Order"
STATE = "Customer Order State"
MESSAGE_PERIOD_ORDER = "Кінець періоду раніше за початок"
MESSAGE_PERIOD_REQUIRED = "Вкажіть початок і кінець періоду"
DEFAULT_STATE_GROUPS = ("open", "in_progress")
ITEM_TABLES = ("Customer Order Inventory", "Customer Order Work", "Customer Order Material")

DEFAULT_GROUPING = ("counterparty",)
GROUPINGS = {
    "counterparty": "counterparty",
    "responsible": "responsible",
    "order_state": "order_state",
    "state_group": "state_group",
    "month": "month",
    "item": "item",
}


def _as_list(value):
    if not value:
        return []
    if isinstance(value, str):
        value = frappe.parse_json(value) if value.strip().startswith("[") else [value]
    return [v for v in value if v]


def expand_counterparties(counterparties):
    """Counterparty groups are replaced by all their elements (nested groups included); elements stay."""
    result = []
    for name in _as_list(counterparties):
        if not frappe.db.get_value("Counterparty", name, "is_group"):
            result.append(name)
            continue
        # the elements below the group by `parent_counterparty` (the table keeps no lft/rgt columns)
        level = [name]
        while level:
            children = frappe.get_all(
                "Counterparty", filters={"parent_counterparty": ["in", level]}, fields=["name", "is_group"]
            )
            result += [c.name for c in children if not c.is_group]
            level = [c.name for c in children if c.is_group]
    return list(dict.fromkeys(result))


def states_of_groups(groups, exclude_marked=False):
    filters = {"state_group": ["in", list(groups)]}
    if exclude_marked:
        filters["deletion_mark"] = 0
    return frappe.get_all(STATE, filters=filters, pluck="name")


def resolve_display_currency(display_currency=None):
    """Accounting-currency rules: without the multi-currency option the accounting currency is the only one."""
    accounting = get_setting("accounting_currency")
    if not display_currency or not is_enabled("use_multi_currency"):
        return accounting
    return display_currency


def normalize(filters=None):
    """Checked and completed parameters as a dict; raises on a wrong period."""
    flt_ = frappe._dict(filters or {})
    if not flt_.get("date_from") or not flt_.get("date_to"):
        frappe.throw(MESSAGE_PERIOD_REQUIRED)
    flt_.date_from, flt_.date_to = getdate(flt_.date_from), getdate(flt_.date_to)
    if flt_.date_from > flt_.date_to:
        frappe.throw(MESSAGE_PERIOD_ORDER)

    if flt_.get("state_group"):
        flt_.order_state = states_of_groups([flt_.state_group])
    elif _as_list(flt_.get("order_state")):
        flt_.order_state = _as_list(flt_.order_state)
    else:
        flt_.order_state = states_of_groups(DEFAULT_STATE_GROUPS, exclude_marked=True)

    if flt_.get("operation_kind") == "work_order" and not is_enabled("use_work_orders"):
        flt_.operation_kind = None
    flt_.counterparty = expand_counterparties(flt_.get("counterparty"))
    flt_.only_overdue = 1 if flt_.get("only_overdue") and int(flt_.only_overdue) else 0
    flt_.display_currency = resolve_display_currency(flt_.get("display_currency"))
    return flt_


def orders_with_item(item):
    """Orders that have a row of the item (stock rows, works or materials)."""
    names = set()
    for doctype in ITEM_TABLES:
        names.update(frappe.get_all(doctype, filters={"item": item, "parenttype": ORDER}, pluck="parent"))
    return list(names)


def select_orders(filters=None) -> list:
    """Posted orders (docstatus 1) by the parameters; the organization restriction comes from User Permissions."""
    flt_ = filters if isinstance(filters, frappe._dict) and "display_currency" in filters else normalize(filters)
    conditions = {
        "docstatus": 1,
        "posting_date": ["between", [flt_.date_from, flt_.date_to]],
        "order_state": ["in", flt_.order_state or [""]],
    }
    if flt_.get("organization"):
        conditions["organization"] = flt_.organization
    if flt_.counterparty:
        conditions["counterparty"] = ["in", flt_.counterparty]
    if flt_.get("responsible"):
        conditions["responsible"] = flt_.responsible
    if flt_.get("operation_kind"):
        conditions["operation_kind"] = flt_.operation_kind
    if flt_.get("item"):
        conditions["name"] = ["in", orders_with_item(flt_.item) or [""]]

    orders = frappe.get_list(
        ORDER,
        filters=conditions,
        fields=[
            "name", "posting_date", "posting_time", "organization", "counterparty", "responsible",
            "order_state", "shipment_date", "document_amount", "currency", "operation_kind",
        ],
        order_by="posting_date asc, posting_time asc, name asc",
        limit_page_length=0,
    )
    if flt_.only_overdue:
        overdue = overdue_orders(orders)
        orders = [o for o in orders if o.name in overdue]
    return orders


def overdue_orders(orders, today=None) -> set:
    """Orders with `shipment_date` < today and an unshipped balance, or a calendar payment due before today and unpaid."""
    today = getdate(today or nowdate())
    names = [o.name for o in orders]
    if not names:
        return set()
    result = set()

    from frappe.beeone.registers.query import current_balance

    from beeone_app.sales.customer_orders_balance import REGISTER

    unshipped = {}
    for row in current_balance(REGISTER, filters={"customer_order": names}, resources=["qty"]) or []:
        unshipped[row.get("customer_order")] = unshipped.get(row.get("customer_order"), 0) + flt(row.get("qty"))
    for order in orders:
        if order.shipment_date and getdate(order.shipment_date) < today and flt(unshipped.get(order.name), 3) > 0:
            result.add(order.name)

    calendar = current_balance(
        "Payment Calendar",
        filters={"planning_document_type": ORDER, "planning_document": names, "direction": "receipt"},
        resources=["amount_currency"],
    ) or []
    unpaid = {}
    for row in calendar:
        if row.get("payment_date") and getdate(row.payment_date) < today:
            unpaid[row.get("planning_document")] = unpaid.get(row.get("planning_document"), 0) + flt(
                row.get("amount_currency")
            )
    result.update(name for name, amount in unpaid.items() if flt(amount, 2) > 0)
    return result


def group_value(order, dimension, state_groups=None):
    if dimension == "state_group":
        return (state_groups or {}).get(order.order_state)
    if dimension == "month":
        return getdate(order.posting_date).strftime("%Y-%m")
    return order.get(dimension)


def normalize_grouping(grouping=None):
    grouping = _as_list(grouping) or list(DEFAULT_GROUPING)
    for dimension in grouping:
        if dimension not in GROUPINGS:
            frappe.throw(f"Невідоме групування «{dimension}»")
    return grouping


def group_orders(orders, grouping=None, sum_fields=("order_amount",)) -> list:
    """Rows Group → … → Order sorted by the order date; every group row carries the sums of `sum_fields`.

    Group rows have `is_group` = 1 and `indent`; an order row has `order` and `indent` = len(grouping).
    The item dimension expands an order into each of its items.
    """
    grouping = normalize_grouping(grouping)
    state_groups = {
        name: group
        for name, group in frappe.get_all(STATE, fields=["name", "state_group"], as_list=True)
    }
    items = {}
    if "item" in grouping:
        for doctype in ITEM_TABLES:
            for row in frappe.get_all(doctype, filters={"parenttype": ORDER, "parent": ["in", [o.name for o in orders] or [""]]}, fields=["parent", "item"]):
                items.setdefault(row.parent, set()).add(row.item)

    def paths(order):
        combos = [[]]
        for dimension in grouping:
            values = sorted(items.get(order.name, {None})) if dimension == "item" else [group_value(order, dimension, state_groups)]
            combos = [c + [v] for c in combos for v in values]
        return combos

    from beeone_app.sales.report.customer_orders_analysis import metrics as order_metrics

    tree = {}
    shown = {}
    with order_metrics.prefetched([o.name for o in orders]):
        for order in orders:
            order.order_amount = order.document_amount
            # indicators of the order (ordered, shipped, remainder, %, paid, overdue): docs/продажі/звіт-аналіз-замовлень.md:42-52
            shown[order.name] = order_metrics.metrics(order.name)
            for path in paths(order):
                node = tree
                for value in path:
                    node = node.setdefault(value, {"__rows": [], "__all": []})
                    node["__all"].append(shown[order.name])
                node["__rows"].append(order)

    rows = []

    def walk(node, level, dims):
        for value in sorted((k for k in node if k not in ("__rows", "__all")), key=lambda v: (v is None, str(v))):
            child = node[value]
            # bo_dims: the dimension values of the row (beeone report_variants.row_dimension)
            group_dims = {**dims, grouping[level]: value}
            rows.append({"group": value, "dimension": grouping[level], "is_group": 1, "indent": level,
                         "bo_dims": group_dims, **order_metrics.group_totals(child["__all"])})
            if level + 1 < len(grouping):
                walk(child, level + 1, group_dims)
            else:
                for order in child["__rows"]:
                    m = shown[order.name]
                    rows.append({"order": order.name, "group": order.name, "bo_dims": group_dims,
                                 "indent": level + 1, "order_state": order.order_state, "state_color": m["state_color"],
                                 "shipment_date": order.shipment_date, "order_amount": order.order_amount,
                                 **{k: m[k] for k in (*order_metrics.SUM_FIELDS, "shipped_percent", "paid_percent", "overdue_days") if k != "order_amount"}})

    walk(tree, 0, {})
    return rows
