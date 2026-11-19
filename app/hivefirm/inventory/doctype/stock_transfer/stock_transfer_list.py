# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-052: Stock Transfer list data (columns, filters) and the document form commands and totals.

Source: docs/склад/переміщення-запасів.md (Форми).
"""

import frappe
from frappe.utils import cint

DOCTYPE = "Stock Transfer"
ORDER_BY = "posting_date desc, posting_time desc, name desc"
COLUMNS = [
    {"fieldname": "name", "label": "Number"},
    {"fieldname": "posting_date", "label": "Date"},
    {"fieldname": "operation_kind", "label": "Operation Kind"},
    {"fieldname": "warehouse_from", "label": "Warehouse From"},
    {"fieldname": "warehouse_to", "label": "Warehouse To"},
    {"fieldname": "responsible", "label": "Responsible"},
    {"fieldname": "comment", "label": "Comment"},
]
FIELDS = ["name", "posting_date", "posting_time", "operation_kind", "warehouse_from", "warehouse_to", "department",
          "responsible", "comment", "docstatus"]
FILTER_FIELDS = ["warehouse", "operation_kind", "period", "only_mine"]
KINDS = {
    "between_warehouses": "Між складами",
    "to_retail": "У роздрібний магазин",
    "to_department": "Передача в підрозділ",
}
NON_FIELD_FILTERS = ("warehouse", "period", "only_mine")

# header of the document form
HEADER_FIELDS = ["name", "posting_date", "operation_kind", "warehouse_from", "warehouse_to", "department"]
# tab «Товари»: the commands
ITEMS_COMMANDS = [
    {"name": "add_row", "label": "Додати"},
    {"name": "pick", "label": "Підбір"},
    {"name": "barcode_scanner", "label": "Сканер"},
    {"name": "serial_numbers", "label": "Серійні номери"},
]
# tab «Додатково»
EXTRA_FIELDS = ["organization", "responsible", "business_line", "expense_item", "comment"]


def get_columns():
    return COLUMNS


def _filters(filters):
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    return dict(filters or {})


def _where(filters, warehouse=None, period=None, only_mine=0):
    where = {k: v for k, v in filters.items() if k not in NON_FIELD_FILTERS}
    if period and len(period) == 2 and period[0] and period[1]:
        where["posting_date"] = ["between", [period[0], period[1]]]
    if cint(only_mine) or cint(filters.get("only_mine")):
        where["responsible"] = frappe.db.get_value(
            "Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name"
        ) or "\0"  # no employee: nothing is «mine»
    where["deletion_mark"] = where.get("deletion_mark", 0)
    return where


@frappe.whitelist()
def get_list_data(filters=None, warehouse=None, operation_kind=None, period=None, only_mine=0, limit=None):
    """Rows newest first; the warehouse filter matches the sending or the receiving side (and the department)."""
    filters = _filters(filters)
    warehouse = warehouse or filters.get("warehouse")
    if operation_kind:
        filters["operation_kind"] = operation_kind
    period = frappe.parse_json(period) if isinstance(period, str) else (period or filters.get("period"))
    where = _where(filters, warehouse, period, only_mine)
    or_filters = None
    if warehouse:
        or_filters = [["warehouse_from", "=", warehouse], ["warehouse_to", "=", warehouse],
                      ["department", "=", warehouse]]
    data = frappe.get_list(
        DOCTYPE,
        filters=where,
        or_filters=or_filters,
        fields=FIELDS,
        order_by=ORDER_BY,
        limit_page_length=cint(limit) or 0,
    )
    for row in data:
        # to_department: the receiver column shows the department
        row["warehouse_to_display"] = row.department if row.operation_kind == "to_department" else row.warehouse_to
        row["operation_kind_label"] = KINDS.get(row.operation_kind, row.operation_kind)
    return {"columns": get_columns(), "data": data}


@frappe.whitelist()
def get_list_settings():
    return {"quick_filters": FILTER_FIELDS, "columns": get_columns(), "sort": ORDER_BY, "kind_labels": KINDS}


def form_totals(doc):
    """Under the table: number of rows, Σ qty × conversion_factor, retail_total (to_retail only)."""
    get = (lambda o, k: o.get(k)) if hasattr(doc, "get") else (lambda o, k: getattr(o, k, None))
    rows = get(doc, "inventory") or []
    base_qty = sum(float(get(r, "qty") or 0) * float(get(r, "conversion_factor") or 1) for r in rows)
    result = {"rows_count": len(rows), "base_qty": round(base_qty, 3)}
    if get(doc, "operation_kind") == "to_retail":
        result["retail_total"] = round(sum(float(get(r, "retail_amount") or 0) for r in rows), 2)
    return result


def form_meta(doc=None):
    return {
        "header_fields": HEADER_FIELDS,
        "tabs": [
            {"name": "items", "label": "Товари", "commands": ITEMS_COMMANDS},
            {"name": "extra", "label": "Додатково", "fields": EXTRA_FIELDS},
        ],
        "items_commands": ITEMS_COMMANDS,
        "totals": form_totals(doc) if doc is not None else None,
    }


@frappe.whitelist()
def get_form_meta(doc=None):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    return form_meta(doc)
