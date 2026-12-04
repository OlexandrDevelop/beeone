# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-058: Stock Reservation list data (columns, filters) and the document form meta (commands, totals).

Source: docs/склад/резервування-запасів.md (Форми). The document has no print formats.
"""

import frappe
from frappe.utils import cint, flt

from beeone_app.inventory.doctype.stock_reservation import stock_reservation_form as form

DOCTYPE = "Stock Reservation"
TABLE = "inventory"
ORDER_BY = "posting_date desc, posting_time desc, name desc"
COLUMNS = [
    {"fieldname": "name", "label": "Number"},
    {"fieldname": "posting_date", "label": "Date"},
    {"fieldname": "warehouse", "label": "Warehouse"},
    {"fieldname": "rows_count", "label": "Rows Count"},
    {"fieldname": "responsible", "label": "Responsible"},
]
FILTER_FIELDS = ["warehouse", "period", "only_mine"]

HEADER_FIELDS = ["name", "posting_date", "warehouse"]
# «Запаси» table: informational columns (read-only) and commands
INFO_COLUMNS = [
    {"fieldname": "free_qty", "label": "Вільно", "read_only": True},
    {"fieldname": "reserved_qty", "label": "Зарезервовано", "read_only": True},
]
ITEMS_COMMANDS = [
    {"name": "pick", "label": "Підбір", "editable": True},
    {"name": "take_all", "label": "Усе", "editable": True},
]
EXTRA_FIELDS = ["responsible", "comment"]
TOTALS = [
    {"label": "Кількість рядків", "fieldname": "rows_count"},
    {"label": "Кількість у базових одиницях", "fieldname": "base_qty"},
]


def get_columns():
    return COLUMNS


def _filters(filters):
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    return dict(filters or {})


def _where(filters, warehouse=None, period=None, only_mine=0):
    where = {k: v for k, v in filters.items() if k not in ("period", "only_mine")}
    if warehouse:
        where["warehouse"] = warehouse
    if period and len(period) == 2 and period[0] and period[1]:
        where["posting_date"] = ["between", [period[0], period[1]]]
    if cint(only_mine) or cint(filters.get("only_mine")):
        where["responsible"] = frappe.db.get_value(
            "Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name"
        ) or "\0"  # no employee: nothing is «mine»
    where["deletion_mark"] = where.get("deletion_mark", 0)
    return where


def _rows_counts(names):
    if not names:
        return {}
    rows = frappe.get_all(
        "Stock Reservation Item",
        filters={"parent": ["in", names], "parenttype": DOCTYPE, "parentfield": TABLE},
        fields=["parent", {"COUNT": "name", "as": "cnt"}],
        group_by="parent",
        order_by=None,
    )
    return {r.parent: cint(r.cnt) for r in rows}


@frappe.whitelist()
def get_list_data(filters=None, warehouse=None, period=None, only_mine=0, limit=None):
    """Rows newest first with `rows_count`, the number of rows of the table «Запаси»."""
    filters = _filters(filters)
    period = frappe.parse_json(period) if isinstance(period, str) else (period or filters.get("period"))
    where = _where(filters, warehouse or filters.get("warehouse"), period, only_mine)
    data = frappe.get_list(
        DOCTYPE,
        filters=where,
        fields=["name", "posting_date", "posting_time", "warehouse", "responsible", "docstatus"],
        order_by=ORDER_BY,
        limit_page_length=cint(limit) or 0,
    )
    counts = _rows_counts([r.name for r in data])
    for row in data:
        row["rows_count"] = counts.get(row.name, 0)
    return {"columns": get_columns(), "data": data}


@frappe.whitelist()
def get_list_settings():
    return {"quick_filters": FILTER_FIELDS, "columns": get_columns(), "sort": ORDER_BY}


def totals(doc):
    """Under the table: number of rows and Σ qty × conversion_factor."""
    rows = form._rows(doc) if doc is not None else []
    return {
        "rows_count": len(rows),
        "base_qty": sum(form._num(r, "qty") * form._num(r, "conversion_factor", 1.0) for r in rows),
    }


def form_commands(doc=None):
    """«Підбір» and «Усе» are available for a draft only."""
    posted = cint(form.pricing._get(doc, "docstatus", 0)) == 1 if doc is not None else False
    return [] if posted else list(ITEMS_COMMANDS)


def form_meta(doc=None):
    return {
        "header_fields": HEADER_FIELDS,
        "info_columns": INFO_COLUMNS,
        "items_commands": form_commands(doc),
        "extra_fields": EXTRA_FIELDS,
        "totals": TOTALS,
        "totals_values": totals(doc),
    }


@frappe.whitelist()
def get_form_meta(doc=None):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    return form_meta(doc)
