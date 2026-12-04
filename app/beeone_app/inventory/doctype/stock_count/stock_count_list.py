# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-027: Stock Count list data (columns, calculated status, filters) and the document form commands.

Source: docs/склад/інвентаризація-запасів.md (Форми, Статуси). The status is `count_status` (SKL-024).
"""

import frappe
from frappe.utils import cint

from beeone_app.inventory.doctype.stock_count import stock_count_form as form

DOCTYPE = "Stock Count"
ORDER_BY = "posting_date desc, posting_time desc, name desc"
COLUMNS = [
    {"fieldname": "name", "label": "Number"},
    {"fieldname": "posting_date", "label": "Date"},
    {"fieldname": "warehouse", "label": "Warehouse"},
    {"fieldname": "surplus_amount", "label": "Surplus Amount"},
    {"fieldname": "shortage_amount", "label": "Shortage Amount"},
    {"fieldname": "status", "label": "Status"},
]
STATUS_COLORS = {"not_posted": "gray", "posted_not_processed": "yellow", "processed": "green"}
FILTER_FIELDS = ["warehouse", "status", "period", "only_mine"]

# tab «Товари»: the commands; `editable` ones are unavailable for a posted document
ITEMS_COMMANDS = [
    {"name": "fill_by_stock", "label": "Заповнити за обліком", "editable": True},
    {"name": "refresh_by_stock", "label": "Оновити за обліком", "editable": True},
    {"name": "pick", "label": "Підбір", "editable": True},
    {"name": "barcode_scanner", "label": "Сканер штрихкодів", "editable": True},
    {"name": "only_deviations", "label": "Лише відхилення", "editable": False},
]
# tab «Додатково»
EXTRA_FIELDS = ["count_start", "count_end", "comment"]
# totals under the table: label -> field
TOTALS = [
    {"label": "Надлишок, сума", "fieldname": "surplus_amount"},
    {"label": "Нестача, сума", "fieldname": "shortage_amount"},
]


def get_columns():
    return COLUMNS


def _filters(filters):
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    return dict(filters or {})


def _status_of(name):
    doc = frappe.get_doc(DOCTYPE, name)
    return form.count_status(doc)


def _where(filters, warehouse=None, period=None, only_mine=0):
    where = {k: v for k, v in filters.items() if k not in ("status", "period", "only_mine")}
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


@frappe.whitelist()
def get_list_data(filters=None, warehouse=None, status=None, period=None, only_mine=0, limit=None):
    """Rows newest first with the calculated `status` (key), its label and colour."""
    filters = _filters(filters)
    status = status or filters.get("status")
    period = frappe.parse_json(period) if isinstance(period, str) else (period or filters.get("period"))
    where = _where(filters, warehouse or filters.get("warehouse"), period, only_mine)
    data = frappe.get_list(
        DOCTYPE,
        filters=where,
        fields=["name", "posting_date", "posting_time", "warehouse", "surplus_amount", "shortage_amount",
                "responsible", "docstatus"],
        order_by=ORDER_BY,
        limit_page_length=cint(limit) or 0,
    )
    rows = []
    for row in data:
        key = _status_of(row.name)
        if status and status not in (key, form.STATUS_LABELS[key]):
            continue
        row["status"] = key
        row["status_label"] = form.STATUS_LABELS[key]
        row["status_color"] = STATUS_COLORS[key]
        rows.append(row)
    return {"columns": get_columns(), "data": rows, "indicator": "status_color"}


@frappe.whitelist()
def get_list_settings():
    return {
        "quick_filters": FILTER_FIELDS,
        "columns": get_columns(),
        "sort": ORDER_BY,
        "status_colors": STATUS_COLORS,
        "status_labels": form.STATUS_LABELS,
    }


def form_commands(doc=None):
    """Commands of the «Товари» tab: all five for a draft, only «Лише відхилення» for a posted document."""
    posted = cint(form._get(doc, "docstatus", 0)) == 1 if doc is not None else False
    return [c for c in ITEMS_COMMANDS if not posted or not c["editable"]]


def form_meta(doc=None):
    return {
        "items_commands": form_commands(doc),
        "extra_fields": EXTRA_FIELDS,
        "totals": TOTALS,
    }


@frappe.whitelist()
def get_form_meta(doc=None):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    return form_meta(doc)
