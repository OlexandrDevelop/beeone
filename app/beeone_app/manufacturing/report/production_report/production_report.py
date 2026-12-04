"""VYR-010 report structure: Production Report (1C: Отчет «Производство»).

Defines the filter and column contract of docs/виробництво/звіт-виробництво.md
only; the aggregation over the Production Orders Register, the Stock register
and the Work In Progress register (show_kind column sets, grouping, drill-down,
conditional formatting, report variants) belongs to the behavior tasks.
"""

from copy import deepcopy

ORDER_STATES = "planned\nin_progress\ncompleted\nclosed\ncanceled"
SHOW_KINDS = "Output\nMaterials Consumption\nCost"

FILTERS = [
    {"fieldname": "date_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "date_to", "label": "Period To", "fieldtype": "Date", "reqd": 1,
     "default": "Today"},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization"},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link",
     "options": "Business Unit"},
    {"fieldname": "production_order", "label": "Production Order", "fieldtype": "Link",
     "options": "Production Order"},
    {"fieldname": "item", "label": "Product", "fieldtype": "Link", "options": "Item"},
    {"fieldname": "order_state", "label": "Order State", "fieldtype": "MultiSelectList",
     "options": ORDER_STATES},
    {"fieldname": "warehouse", "label": "Warehouse", "fieldtype": "Link",
     "options": "Business Unit"},
    {"fieldname": "show_kind", "label": "Show", "fieldtype": "Select", "options": SHOW_KINDS,
     "default": "Output", "reqd": 1},
]

COLUMNS = [
    {"fieldname": "production_order", "label": "Production Order", "fieldtype": "Link",
     "options": "Production Order", "width": 180},
    {"fieldname": "item", "label": "Product", "fieldtype": "Link", "options": "Item",
     "width": 200},
    {"fieldname": "ordered", "label": "Ordered", "fieldtype": "Float", "width": 110,
     "precision": 3},
    {"fieldname": "produced", "label": "Produced", "fieldtype": "Float", "width": 110,
     "precision": 3},
    {"fieldname": "remaining", "label": "Remaining To Produce", "fieldtype": "Float",
     "width": 130, "precision": 3},
    {"fieldname": "done_percent", "label": "Completion, %", "fieldtype": "Percent",
     "width": 110, "precision": 1},
    {"fieldname": "materials_cost", "label": "Materials Consumed", "fieldtype": "Currency",
     "width": 130, "precision": 2},
    {"fieldname": "labour_cost", "label": "Labour Cost", "fieldtype": "Currency",
     "width": 130, "precision": 2},
    {"fieldname": "total_cost", "label": "Output Cost", "fieldtype": "Currency",
     "width": 130, "precision": 2},
    {"fieldname": "unit_cost", "label": "Unit Cost", "fieldtype": "Currency", "width": 120,
     "precision": 2},
    {"fieldname": "finish_date", "label": "Finish Date", "fieldtype": "Date", "width": 110},
    {"fieldname": "overdue_days", "label": "Overdue, Days", "fieldtype": "Int", "width": 100},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


REPORT = "Production Report"
DETAIL = "detail"
SUMS = ("ordered", "produced", "remaining", "materials_cost", "labour_cost", "total_cost", "qty")
QTY_FIELDS = ("ordered", "produced", "remaining", "qty")


def get_report_structure(filters=None):
    """The tab «Структура»: the levels are the production order, the product and its variant; the detail records
    (the default: the rows by order and product as before) are the rows themselves. Resources: ordered over
    produced (and the remaining), the materials over the labour cost."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[
            ("production_order", "Production Order"), ("item", "Product"), ("item_variant", "Item Variant"),
            (DETAIL, "Detail Records"),
        ],
        default=[DETAIL],
        resources=[
            ("output", "Ordered", ("ordered", "Ordered"), ("produced", "Produced"), ("remaining", "Remaining To Produce")),
            ("cost_parts", "Materials Consumed", ("materials_cost", "Materials Consumed"), ("labour_cost", "Labour Cost")),
        ],
    )


def _structure(columns, data):
    from beeone_app.administration.report import report_structure

    return report_structure.apply_list(
        REPORT, get_report_structure(), columns, data, SUMS, detail=DETAIL,
        label=report_structure.labeller(doctypes={"item": "Item"}),
        value=lambda row, key: row.get("production_order") if key == DETAIL else row.get(key),
        precision={f: 3 for f in QTY_FIELDS},
    )


def execute(filters=None):
    """Order balances, stock output and independent WIP cost movements."""
    import json
    import frappe
    from frappe.utils import getdate, flt, nowdate

    filters = frappe._dict(filters or {})
    end = getdate(filters.date_to or nowdate())
    start = getdate(filters.date_from or end.replace(day=1))
    if start > end:
        frappe.throw(frappe._("Invalid reporting period"))
    order_filters = {}
    for field in ("organization", "department"):
        if filters.get(field):
            order_filters[field] = filters[field]
    states = filters.order_state or []
    if isinstance(states, str):
        try:
            states = json.loads(states)
        except ValueError:
            states = [states]
    if filters.production_order:
        order_filters["name"] = filters.production_order
    elif states:
        order_filters["state"] = ["in", states if isinstance(states, list) else [states]]
    orders = {r.name: r for r in frappe.get_list("Production Order", filters=order_filters,
        fields=["name", "finish_date"], limit_page_length=0)}
    if not orders:
        return _structure(get_columns(), [])
    dimensions = {"production_order": ["in", list(orders)], "posting_date": ["<=", end]}
    if filters.organization:
        dimensions["organization"] = filters.organization
    groups = {}
    def row(order, item, variant=None):
        return groups.setdefault((order, item, variant or ""), dict(production_order=order, item=item,
            item_variant=variant or None, ordered=0.0, produced=0.0, remaining=0.0,
            materials_cost=0.0, labour_cost=0.0, total_cost=0.0))
    for movement in frappe.get_list("Production Orders Register", filters=dimensions,
        fields=["production_order", "item", "item_variant", "posting_date", "direction", "qty"],
        limit_page_length=0):
        current = row(movement.production_order, movement.item, movement.item_variant)
        sign = -1 if movement.direction == "expense" else 1
        current["remaining"] += flt(movement.qty) * sign
        if movement.direction == "receipt" and movement.posting_date >= start:
            current["ordered"] += flt(movement.qty)
    production_filters = {"production_order": ["in", list(orders)], "docstatus": 1,
                          "posting_date": ["between", [start, end]]}
    if filters.department:
        production_filters["department"] = filters.department
    productions = {r.name: r.production_order for r in frappe.get_list("Production", filters=production_filters,
        fields=["name", "production_order"], limit_page_length=0)}
    material_rows = []
    if productions:
        stock_filters = {"registrar_type": "Production", "registrar": ["in", list(productions)]}
        if filters.warehouse and filters.show_kind != "Cost":
            stock_filters["warehouse"] = filters.warehouse
        for movement in frappe.get_list("Stock", filters=stock_filters,
            fields=["registrar", "item", "item_variant", "qty", "amount", "direction"], limit_page_length=0):
            order = productions[movement.registrar]
            if movement.direction == "receipt":
                row(order, movement.item, movement.item_variant)["produced"] += flt(movement.qty)
            elif filters.show_kind == "Materials Consumption":
                material_rows.append(dict(production_order=order, item=movement.item,
                    item_variant=movement.item_variant, qty=flt(movement.qty), materials_cost=flt(movement.amount)))
    wip_filters = dict(dimensions, posting_date=["between", [start, end]])
    if filters.department:
        wip_filters["department"] = filters.department
    for movement in frappe.get_list("Work In Progress", filters=wip_filters,
        fields=["production_order", "product", "product_variant", "direction", "cost_element", "amount"],
        limit_page_length=0):
        current = row(movement.production_order, movement.product, movement.product_variant)
        value = flt(movement.amount)
        if movement.direction == "expense":
            current["total_cost"] += value
        elif movement.cost_element == "materials":
            current["materials_cost"] += value
        elif movement.cost_element in ("labour", "ssc"):
            current["labour_cost"] += value
    data = []
    for current in groups.values():
        if filters.item and current["item"] != filters.item:
            continue
        order = orders[current["production_order"]]
        current["finish_date"] = order.finish_date
        current["overdue_days"] = max((end - getdate(order.finish_date)).days, 0) if order.finish_date and current["remaining"] > 0 else 0
        current["done_percent"] = flt(current["produced"] / current["ordered"] * 100, 1) if current["ordered"] else 0
        current["unit_cost"] = flt(current["total_cost"] / current["produced"], 2) if current["produced"] else 0
        for key in ("materials_cost", "labour_cost", "total_cost"):
            current[key] = flt(current[key], 2)
        data.append(current)
    columns = get_columns()
    if filters.show_kind == "Materials Consumption":
        columns.append(dict(fieldname="qty", label="Quantity", fieldtype="Float", precision=3))
        data.extend(r for r in material_rows if not filters.item or r["item"] == filters.item)
    data = sorted(data, key=lambda r: (str(orders[r["production_order"]].finish_date or ""),
                                       r["production_order"], r["item"] or ""))
    return _structure(columns, data)
