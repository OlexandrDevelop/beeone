# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-005: Storage Bin hierarchical list by warehouse and select form with the balance column
(docs/склад/комірки.md, «Форми»). The bulk creation command is `storage_bin.bulk_create_bins`."""

import frappe
from frappe.utils import cint

from beeone_app.inventory.doctype.storage_bin.storage_bin import bulk_create_bins  # noqa: F401

DOCTYPE = "Storage Bin"
LIMIT = 50
COLUMNS = [
    {"fieldname": "title", "label": "Title"},
    {"fieldname": "warehouse", "label": "Warehouse"},
    {"fieldname": "barcode", "label": "Barcode"},
    {"fieldname": "is_default", "label": "Is Default"},
    {"fieldname": "positions_count", "label": "Positions Count"},
]
FIELDS = ["name", "code", "title", "warehouse", "barcode", "is_default", "is_group", "parent_bin"]


def get_columns():
    return COLUMNS


def _filters(filters):
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    return filters or {}


def _warehouse_of(filters):
    value = filters.get("warehouse")
    if isinstance(value, (list, tuple)):  # [operator, value] as in list view filters
        value = value[-1] if value and value[0] == "=" else None
    return value or None


def _positions(warehouse=None):
    """{bin: set of items} with a non-zero balance in Stock In Warehouses."""
    rows = frappe.db.sql(
        """select bin, item from "tabStock In Warehouses"
        where bin is not null and (%(warehouse)s is null or warehouse = %(warehouse)s)
        group by bin, item, item_variant, batch having sum(qty) <> 0""",
        {"warehouse": warehouse},
        as_dict=True,
    )
    result = {}
    for row in rows:
        result.setdefault(row.bin, set()).add(row.item)
    return result


@frappe.whitelist()
def get_list_data(filters=None):
    """Hierarchical list: rows in tree order with `indent`; creation needs a warehouse filter."""
    filters = _filters(filters)
    warehouse = _warehouse_of(filters)
    query = {"deletion_mark": 0}
    if warehouse:
        query["warehouse"] = warehouse
    bins = frappe.get_all(DOCTYPE, filters=query, fields=FIELDS, order_by="title asc")
    by_parent = {}
    for row in bins:
        by_parent.setdefault(row.parent_bin if row.parent_bin in {b.name for b in bins} else None, []).append(row)
    positions = _positions(warehouse)

    def items_of(row):
        items = set(positions.get(row.name, ()))
        for child in by_parent.get(row.name, ()):
            items |= items_of(child)
        return items

    data = []

    def walk(parent, indent):
        for row in by_parent.get(parent, ()):
            data.append(
                {
                    "name": row.name,
                    "title": row.title,
                    "warehouse": row.warehouse,
                    "barcode": row.barcode,
                    "is_default": cint(row.is_default),
                    "is_group": cint(row.is_group),
                    "parent_bin": row.parent_bin,
                    "indent": indent,
                    "positions_count": len(items_of(row)),
                }
            )
            walk(row.name, indent + 1)

    walk(None, 0)
    return {"columns": COLUMNS, "data": data, "create_allowed": bool(warehouse)}


@frappe.whitelist()
def search(txt="", warehouse=None, item=None, limit=LIMIT):
    """Select form: elements of the document warehouse; search by title, code, barcode.

    `balance` is the balance of `item` in the bin from Stock In Warehouses (empty without `item`).
    """
    txt = (txt or "").strip()
    filters = {"deletion_mark": 0, "is_group": 0}
    if warehouse:
        filters["warehouse"] = warehouse
    or_filters = (
        [["title", "like", f"%{txt}%"], ["code", "like", f"%{txt}%"], ["barcode", "like", f"%{txt}%"]] if txt else None
    )
    rows = frappe.get_all(
        DOCTYPE,
        filters=filters,
        or_filters=or_filters,
        fields=["name", "code", "title", "warehouse", "barcode", "is_default"],
        order_by="title asc",
        limit_page_length=cint(limit),
    )
    balances = {}
    if item and rows:
        balances = dict(
            frappe.db.sql(
                """select bin, sum(qty) from "tabStock In Warehouses"
                where item = %s and bin in %s group by bin""",
                (item, tuple(r.name for r in rows)),
            )
        )
    for row in rows:
        row["balance"] = (balances.get(row.name) or 0) if item else None
    return rows
