"""PRD-014 report structure: Customer Orders Analysis.

PRD-175: parameters, selection and grouping of orders live in filters.py; indicators in metrics.py (PRD-176);
PRD-177: variants in variants.py, drill-down in drilldown.py; row styles, export and selfcheck are here.
"""

from copy import deepcopy

import frappe
from frappe.utils import getdate, nowdate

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
        "label": "Counterparty",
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
        "options": "Customer Order State"
    },
    {
        "fieldname": "state_group",
        "label": "State Group",
        "fieldtype": "Select",
        "options": "\nopen\nin_progress\ncompleted\ncanceled"
    },
    {
        "fieldname": "operation_kind",
        "label": "Operation Kind",
        "fieldtype": "Select",
        "options": "\nsale\nwork_order"
    },
    {
        "fieldname": "item",
        "label": "Item",
        "fieldtype": "Link",
        "options": "Item"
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
        "options": "Customer Order",
        "width": 160
    },
    {
        "fieldname": "order_state",
        "label": "State",
        "fieldtype": "Link",
        "options": "Customer Order State",
        "width": 140
    },
    {
        "fieldname": "order_amount",
        "label": "Order Amount",
        "fieldtype": "Currency",
        "width": 130,
        "precision": 2
    },
    {
        "fieldname": "ordered_qty",
        "label": "Ordered Qty",
        "fieldtype": "Float",
        "width": 110,
        "precision": 3
    },
    {
        "fieldname": "shipped_qty",
        "label": "Shipped Qty",
        "fieldtype": "Float",
        "width": 110,
        "precision": 3
    },
    {
        "fieldname": "unshipped_qty",
        "label": "Remaining To Ship",
        "fieldtype": "Float",
        "width": 130,
        "precision": 3
    },
    {
        "fieldname": "shipped_percent",
        "label": "Shipped, %",
        "fieldtype": "Percent",
        "width": 100
    },
    {
        "fieldname": "shipped_amount",
        "label": "Shipped Amount",
        "fieldtype": "Currency",
        "width": 130,
        "precision": 2
    },
    {
        "fieldname": "paid_amount",
        "label": "Paid",
        "fieldtype": "Currency",
        "width": 120,
        "precision": 2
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
        "width": 120,
        "precision": 2
    },
    {
        "fieldname": "shipment_date",
        "label": "Shipment Date",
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

# Number formats of the columns: quantities `# ###,###`, amounts `# ###,##`, percents `0,0 %`.
DEFAULT_STATE_GROUPS = ("open", "in_progress")


def get_filters():
    """Return an independent copy of the filter definitions with the computed defaults."""
    filters = deepcopy(FILTERS)
    today = getdate(nowdate())
    for flt in filters:
        if flt["fieldname"] == "date_from":
            flt["default"] = today.replace(day=1).isoformat()
        elif flt["fieldname"] == "date_to":
            flt["default"] = today.isoformat()
        elif flt["fieldname"] == "order_state":
            flt["default"] = default_order_states()
    return filters


def default_order_states():
    """Customer Order State records of the groups `open` and `in_progress`."""
    return frappe.get_all("Customer Order State", filters={"state_group": ["in", list(DEFAULT_STATE_GROUPS)]}, pluck="name")


def get_columns():
    """Return an independent copy of the column definitions."""
    return deepcopy(COLUMNS)


DATE_STYLE_OVERDUE = "red"


def row_style(row) -> dict:
    """Row colour = colour of the order state; the shipment date of an overdue order is red text."""
    row = row or {}
    color = row.get("state_color")
    if not color and row.get("order_state") and not row.get("is_group"):
        from beeone_app.sales.report.customer_orders_analysis.metrics import state_info

        color = state_info(row["order_state"])[1]
    style = {"row_color": color, "shipment_date": None}
    if (row.get("overdue_days") or 0) > 0:
        style["shipment_date"] = DATE_STYLE_OVERDUE
    return style


def selfcheck(filters=None) -> dict:
    """Invariants of the doc «Перевірка правильності»; each key is a list of violations (empty = holds).

    unshipped: `unshipped_qty` of an order differs from the balance of the register «Замовлення покупців»;
    paid: Σ `paid_amount` of a counterparty exceeds Σ payments of «Розрахунки з покупцями» by the order;
    completed: an order of the group «Завершене» has `unshipped_qty` ≠ 0.
    """
    from frappe.beeone.registers.query import current_balance

    from beeone_app.sales.report.customer_orders_analysis import filters as order_filters
    from beeone_app.sales.report.customer_orders_analysis import metrics as order_metrics

    params = order_filters.normalize(filters)
    orders = order_filters.select_orders(params)
    names = [o.name for o in orders]
    balances = {}
    for row in current_balance(order_metrics.ORDERS_REGISTER, filters={"customer_order": names or [""]}, resources=["qty"]) or []:
        balances[row.get("customer_order")] = balances.get(row.get("customer_order"), 0) + frappe.utils.flt(row.get("qty"))

    result = {"unshipped": [], "paid": [], "completed": []}
    paid_by_counterparty = {}
    with order_metrics.prefetched(names):
        for order in orders:
            row = order_metrics.metrics(order)
            group = order_metrics.state_info(order.order_state)[0]
            balance = frappe.utils.flt(balances.get(order.name), 3)
            if frappe.utils.flt(row["unshipped_qty"], 3) != balance:
                result["unshipped"].append(order.name)
            if group == "completed" and row["unshipped_qty"] != 0:
                result["completed"].append(order.name)
            paid_by_counterparty[order.counterparty] = paid_by_counterparty.get(order.counterparty, 0) + row["paid_amount"]

    payments = {}
    for order in orders:
        payments[order.counterparty] = payments.get(order.counterparty, 0) + _settled(order.name)
    for counterparty, paid in paid_by_counterparty.items():
        if frappe.utils.flt(paid, 2) > frappe.utils.flt(payments.get(counterparty), 2):
            result["paid"].append(counterparty)
    return result


def _settled(order_name) -> float:
    """Σ payments of the order in the settlements register (advance and debt, any registrar)."""
    from beeone_app.sales.report.customer_orders_analysis import metrics as order_metrics

    rows = frappe.get_all(
        order_metrics.SETTLEMENTS,
        filters={"customer_order": order_name, "settlement_type": ["in", ["advance", "debt"]]},
        fields=["amount"],
        limit_page_length=0,
    )
    return frappe.utils.flt(sum(abs(frappe.utils.flt(r.amount)) for r in rows), 2)


@frappe.whitelist()
def export_file(filters=None, file_type="xlsx"):
    """Excel/PDF file of the report as the screen shows it, through the platform `report_export`."""
    from frappe.beeone import report_export as export

    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    columns, rows = execute(filters)
    table = {
        "title": "Аналіз замовлень покупців",
        "columns": [{"key": c["fieldname"], "label": c["label"], "kind": "text"} for c in columns],
        "rows": [
            {"kind": "group" if r.get("is_group") else "item", "level": r.get("indent") or 0, "cells": {c["fieldname"]: r.get(c["fieldname"]) for c in columns}}
            for r in rows
        ],
    }
    content = export.to_pdf(table) if file_type == "pdf" else export.to_xlsx(table)
    frappe.response["filename"] = f"customer_orders_analysis.{'pdf' if file_type == 'pdf' else 'xlsx'}"
    frappe.response["filecontent"] = content
    frappe.response["type"] = "binary"


REPORT = "Customer Orders Analysis"
DIMENSION_LABELS = {
    "counterparty": "Customer",
    "responsible": "Responsible",
    "order_state": "State",
    "state_group": "State Group",
    "month": "Month",
    "item": "Item",
    "order": "Customer Order",
}


# the DocTypes of the grouping dimensions: the title of a group row
GROUP_DOCTYPES = {
    "counterparty": "Counterparty",
    "responsible": "Employee",
    "order_state": "Customer Order State",
    "item": "Item",
}


def get_report_structure(filters=None):
    """The tab «Структура» (beeone report_variants): the grouping dimensions of the report (default Counterparty;
    the orders are listed under the deepest group) and the resources ordered / shipped / remaining, the order
    amount / shipped amount, paid / to pay."""
    from beeone_app.administration.report import report_structure
    from beeone_app.sales.report.customer_orders_analysis import filters as order_filters

    from beeone_app.administration.report import registrar_level

    return report_structure.build(
        dimensions=[*((k, DIMENSION_LABELS[k]) for k in order_filters.GROUPINGS), registrar_level.dimension()],
        default=list(order_filters.DEFAULT_GROUPING),
        resources=[
            ("qty", "Ordered Qty", ("ordered_qty", "Ordered Qty"), ("shipped_qty", "Shipped Qty"),
             ("unshipped_qty", "Remaining To Ship")),
            ("amounts", "Order Amount", ("order_amount", "Order Amount"), ("shipped_amount", "Shipped Amount")),
            ("payment", "Paid", ("paid_amount", "Paid"), ("unpaid_amount", "To Pay")),
        ],
    )


def _documents(order_names):
    """{order: [document rows]} of «Документ-реєстратор»: the movements of the register «Замовлення покупців» (the
    order itself, the shipments and the closing of the order), the sales (shipped amount) and the payments by the
    documents that made them, as the indicators of the order count them (metrics.py)."""
    from beeone_app.administration.report import registrar_level
    from beeone_app.sales.report.customer_orders_analysis import metrics as order_metrics

    found = {}

    def doc(order, row):
        key = f"{row.registrar_type}{registrar_level.SEP}{row.registrar}"
        moment = (str(row.posting_date or ""), str(row.posting_time or "").zfill(8))
        entry = found.setdefault(order, {}).setdefault(key, {
            registrar_level.KEY: key, "_reg_date": moment[0], "_reg_time": moment[1], "_turn": 0.0, "_paid": 0.0,
            "order_amount": 0.0, "ordered_qty": 0.0, "shipped_qty": 0.0, "shipped_amount": 0.0, "paid_amount": 0.0,
        })
        if moment < (entry["_reg_date"], entry["_reg_time"]):
            entry["_reg_date"], entry["_reg_time"] = moment
        return entry

    names = list(order_names) or [""]
    fields = ["registrar_type", "registrar", "posting_date", "posting_time"]
    for row in frappe.get_all(order_metrics.ORDERS_REGISTER, filters={"customer_order": ["in", names]},
                              fields=["customer_order", "qty", *fields], limit_page_length=0):
        entry, qty = doc(row.customer_order, row), frappe.utils.flt(row.qty)
        entry["_turn"] += qty
        if qty > 0:
            entry["ordered_qty"] += qty
        elif row.registrar_type != order_metrics.ORDER:
            entry["shipped_qty"] -= qty
    for row in frappe.get_all(order_metrics.SALES_REGISTER, filters={"customer_order": ["in", names]},
                              fields=["customer_order", "amount", "vat_amount", *fields], limit_page_length=0):
        doc(row.customer_order, row)["shipped_amount"] += frappe.utils.flt(row.amount) + frappe.utils.flt(row.vat_amount)
    for row in frappe.get_all(
        order_metrics.SETTLEMENTS,
        filters={"customer_order": ["in", names], "settlement_type": ["in", ["advance", "debt"]],
                 "registrar_type": ["in", [*order_metrics.RECEIPT_DOCUMENTS, *order_metrics.REFUND_DOCUMENTS]]},
        fields=["customer_order", "amount", "direction", "settlement_type", *fields], limit_page_length=0,
    ):
        credit = (row.settlement_type == "advance") == (row.direction == "receipt")
        doc(row.customer_order, row)["paid_amount"] += abs(frappe.utils.flt(row.amount)) * (1 if credit else -1)
    return {order: sorted(docs.values(), key=lambda d: registrar_level.moment([d])) for order, docs in found.items()}


def with_documents(rows):
    """The rows of the orders, each followed by its documents (the level «Документ-реєстратор», as in 1C: in the
    order of the documents, the remaining to ship and to pay running from document to document; a double click opens
    the document). The order amount belongs to the order itself."""
    from beeone_app.administration.report import registrar_level
    from beeone_app.sales.report.customer_orders_analysis import metrics as order_metrics

    documents = _documents(row["order"] for row in rows if row.get("order") and not row.get("is_group"))
    titles = registrar_level.titles({d[registrar_level.KEY] for docs in documents.values() for d in docs})
    out = []
    for row in rows:
        out.append(row)
        if row.get("is_group") or not row.get("order"):
            continue
        to_ship = to_pay = 0.0
        for entry in documents.get(row["order"], []):
            key = entry[registrar_level.KEY]
            doctype, name = registrar_level.split(key)
            if doctype == order_metrics.ORDER and name == row["order"]:
                entry["order_amount"] = frappe.utils.flt(row.get("order_amount"))
            to_ship += entry["_turn"]
            to_pay += entry["order_amount"] - entry["paid_amount"]
            title = titles.get(key, name)
            out.append({
                "group": title, "indent": (row.get("indent") or 0) + 1, "bo_dims": row.get("bo_dims"),
                "bo_document": registrar_level.document(key, title),
                **{f: frappe.utils.flt(entry[f], 3 if f.endswith("_qty") else order_metrics.MONEY_PRECISION)
                   for f in ("order_amount", "ordered_qty", "shipped_qty", "shipped_amount", "paid_amount")},
                "unshipped_qty": frappe.utils.flt(to_ship, order_metrics.QTY_PRECISION),
                "unpaid_amount": max(frappe.utils.flt(to_pay, order_metrics.MONEY_PRECISION), 0.0),
            })
    return out


def execute(filters=None):
    """Columns and the grouped orders; `grouping` of the filters picks the dimensions (default Counterparty → Order),
    without it the levels of the tab «Структура»."""
    from beeone_app.administration.report import registrar_level, report_structure
    from beeone_app.sales.report.customer_orders_analysis import filters as order_filters

    params = order_filters.normalize(filters)
    orders = order_filters.select_orders(params)
    grouping = (filters or {}).get("grouping")
    structure = get_report_structure(filters)
    user_settings = report_structure.settings(REPORT)
    if not order_filters._as_list(grouping):
        grouping = report_structure.chosen_levels(structure, user_settings) or grouping
    # «Документ-реєстратор» is not a group of orders: the documents of an order go under the row of the order
    by_registrar = registrar_level.KEY in order_filters._as_list(grouping)
    if by_registrar:
        grouping = [d for d in order_filters._as_list(grouping) if d != registrar_level.KEY]
    rows = order_filters.group_orders(orders, grouping)
    # the first column is the group (the title of the counterparty, the state ...) or the order of the row: a group
    # row has no order, so its title was not shown in the column "Order"
    label = report_structure.labeller(doctypes=GROUP_DOCTYPES, labels={"state_group": {}})
    for row in rows:
        row["group"] = label(row["dimension"], row["group"]) if row.get("is_group") else label("order", row["order"])
    if by_registrar:
        rows = with_documents(rows)
    columns = [{**report_structure.GROUP_COLUMN, "label": "Order"}] + [c for c in get_columns() if c["fieldname"] != "order"]
    return report_structure.stack(columns, rows, structure, user_settings)
