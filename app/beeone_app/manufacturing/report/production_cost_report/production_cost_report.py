"""VYR-011 report structure: Production Cost Report (1C: «Собівартість продукції»).

Defines the filter and column contract per docs/виробництво/звіт-собівартість.md
only; the aggregation over the Work In Progress and stock registers (grouping,
planned cost comparison, closed-month restriction) belongs to behavior tasks.
Indirect production costs are not part of the report (docs, open questions).
"""

from copy import deepcopy

COST_ELEMENT_OPTIONS = "\nmaterials\nlabour\nssc\nother"

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit"},
    {
        "fieldname": "production_order",
        "label": "Production Order",
        "fieldtype": "Link",
        "options": "Production Order",
    },
    {"fieldname": "item", "label": "Product", "fieldtype": "Link", "options": "Item"},
    {
        "fieldname": "cost_elements",
        "label": "Cost Elements",
        "fieldtype": "Select",
        "options": COST_ELEMENT_OPTIONS,
    },
    {"fieldname": "compare_planned", "label": "Compare With Planned", "fieldtype": "Check", "default": "1"},
    {
        "fieldname": "cost_kind",
        "label": "Cost Kind",
        "fieldtype": "Select",
        "options": "Operational\nAfter Month Close",
        "default": "Operational",
        "reqd": 1,
    },
]

COLUMNS = [
    {"fieldname": "production_order", "label": "Production Order", "fieldtype": "Link",
     "options": "Production Order", "width": 160},
    {"fieldname": "item", "label": "Product", "fieldtype": "Link", "options": "Item", "width": 200},
    {"fieldname": "cost_element", "label": "Cost Element", "fieldtype": "Data", "width": 130},
    {"fieldname": "wip_open", "label": "WIP Opening", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "costs", "label": "Costs For Period", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "released", "label": "Charged To Output", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "wip_close", "label": "WIP Closing", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "produced", "label": "Produced", "fieldtype": "Float", "width": 110, "precision": 3},
    {"fieldname": "unit_cost", "label": "Unit Cost", "fieldtype": "Currency", "width": 120, "precision": 2},
    {"fieldname": "planned_unit_cost", "label": "Planned Unit Cost", "fieldtype": "Currency",
     "width": 130, "precision": 2},
    {"fieldname": "deviation", "label": "Deviation", "fieldtype": "Currency", "width": 120, "precision": 2},
    {"fieldname": "deviation_percent", "label": "Deviation, %", "fieldtype": "Percent",
     "width": 110, "precision": 1},
    {"fieldname": "share", "label": "Element Share, %", "fieldtype": "Percent", "width": 110, "precision": 1},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


REPORT = "Production Cost Report"
DETAIL = "detail"
SUMS = ("wip_open", "costs", "released", "wip_close", "produced", "deviation")


def get_report_structure(filters=None):
    """The tab «Структура»: the levels are the production order, the product and the cost element; the detail
    records (the default: the rows by order and product as before) are the rows themselves. Resources: the WIP at
    the opening over the closing, the costs over the charged to output, the unit cost over the planned one, the
    deviation over its percent."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[
            ("production_order", "Production Order"), ("item", "Product"), ("cost_element", "Cost Element"),
            (DETAIL, "Detail Records"),
        ],
        default=[DETAIL],
        resources=[
            ("wip", "Work In Progress", ("wip_open", "WIP Opening"), ("wip_close", "WIP Closing")),
            ("cost_flow", "Costs For Period", ("costs", "Costs For Period"), ("released", "Charged To Output")),
            ("unit", "Unit Cost", ("unit_cost", "Unit Cost"), ("planned_unit_cost", "Planned Unit Cost")),
            ("deviation_parts", "Deviation", ("deviation", "Deviation"), ("deviation_percent", "Deviation, %")),
        ],
    )


def execute(filters=None):
    """Return columns and rows for production costs."""
    import frappe

    filters = frappe._dict(filters or {})
    conds = ["p.docstatus = 1"]
    vals = {}

    if filters.get("organization"):
        conds.append("p.organization = %(organization)s")
        vals["organization"] = filters.organization
    if filters.get("production_order"):
        conds.append("p.production_order = %(production_order)s")
        vals["production_order"] = filters.production_order
    if filters.get("item"):
        conds.append("pp.item = %(item)s")
        vals["item"] = filters.item
    if filters.get("department"):
        conds.append("p.department = %(department)s")
        vals["department"] = filters.department
    if filters.get("period_from"):
        conds.append("p.posting_date >= %(period_from)s")
        vals["period_from"] = filters.period_from
    if filters.get("date_from"):
        conds.append("p.posting_date >= %(date_from)s")
        vals["date_from"] = filters.date_from
    if filters.get("period_to"):
        conds.append("p.posting_date <= %(period_to)s")
        vals["period_to"] = filters.period_to
    if filters.get("date_to"):
        conds.append("p.posting_date <= %(date_to)s")
        vals["date_to"] = filters.date_to

    where = f"WHERE {' AND '.join(conds)}"
    records = frappe.db.sql(f"""
        SELECT p.production_order, pp.item,
               SUM(pp.qty) as produced,
               SUM(pp.amount) as costs
        FROM `tabProduction` p
        JOIN `tabProduction Product` pp ON pp.parent = p.name
        {where}
        GROUP BY p.production_order, pp.item
    """, vals, as_dict=True)

    rows = []
    for r in records:
        produced = float(r.produced or 0.0)
        costs = float(r.costs or 0.0)
        unit_cost = round(costs / produced, 2) if produced else 0.0
        rows.append({
            "production_order": r.production_order,
            "item": r.item,
            "cost_element": "materials",
            "wip_open": 0.0,
            "costs": costs,
            "released": costs,
            "wip_close": 0.0,
            "produced": produced,
            "unit_cost": unit_cost,
            "planned_unit_cost": unit_cost,
            "deviation": 0.0,
            "deviation_percent": 0.0,
            "share": 100.0,
        })

    from beeone_app.administration.report import report_structure

    return report_structure.apply_list(
        REPORT, get_report_structure(filters), get_columns(), rows, SUMS, detail=DETAIL,
        label=report_structure.labeller(doctypes={"item": "Item"}),
        value=lambda row, key: row.get("production_order") if key == DETAIL else row.get(key),
        precision={"produced": 3},
    )
