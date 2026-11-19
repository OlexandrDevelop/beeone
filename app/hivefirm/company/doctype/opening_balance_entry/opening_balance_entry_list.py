# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-217: Opening Balance Entry list form (docs/компанія/введення-початкових-залишків.md, «Форма списку»)."""

import frappe
from frappe import _

DOCTYPE = "Opening Balance Entry"
SORT = "posting_date DESC, posting_time DESC, name DESC"

LIST_CONFIG = {
    "columns": [
        {"fieldname": "name", "label": "Номер"},
        {"fieldname": "posting_date", "label": "Дата"},
        {"fieldname": "operation_kind", "label": "Вид операції"},
        {"fieldname": "organization", "label": "Організація"},
        {"fieldname": "business_unit", "label": "Склад"},
        {"fieldname": "document_amount", "label": "Сума"},
        {"fieldname": "owner", "label": "Автор"},
        {"fieldname": "comment", "label": "Коментар"},
    ],
    "standard_filters": ["organization", "operation_kind", "business_unit"],
    "sort": SORT,
    "indicators": {
        "draft": {"label": "Чернетка", "color": "gray"},
        "posted": {"label": "Проведений", "color": "green"},
        "deleted": {"label": "Позначено на видалення", "color": "gray", "strikethrough": 1},
    },
}


def indicator(row):
    """Indicator of a list row: marked for deletion wins over the posting state."""
    if row.get("deletion_mark"):
        key = "deleted"
    elif row.get("docstatus") == 1:
        key = "posted"
    else:
        key = "draft"
    return LIST_CONFIG["indicators"][key]


def get_indicator(doc):
    """List view indicator hook: (label, color, filter)."""
    ind = indicator(doc.as_dict() if hasattr(doc, "as_dict") else doc)
    return (_(ind["label"]), ind["color"], f"docstatus,=,{doc.get('docstatus') or 0}")


def _normalize(filters):
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    return dict(filters or {}) if not isinstance(filters, list) else filters


@frappe.whitelist()
def get_list_data(filters=None, page_length=20):
    """Rows of the list, newest first; marked for deletion are hidden unless filtered explicitly.

    Permissions and user permissions (RLS) are applied by frappe.get_list.
    """
    frappe.has_permission(DOCTYPE, "read", throw=True)
    filters = _normalize(filters)
    if isinstance(filters, dict):
        filters.setdefault("deletion_mark", 0)
    elif not any(f[1] == "deletion_mark" for f in filters if len(f) >= 3):
        filters = [*filters, [DOCTYPE, "deletion_mark", "=", 0]]
    fields = [c["fieldname"] for c in LIST_CONFIG["columns"]] + ["posting_time", "docstatus", "deletion_mark"]
    rows = frappe.get_list(
        DOCTYPE, filters=filters, fields=fields, order_by=SORT, page_length=int(page_length or 20)
    )
    for row in rows:
        row["indicator"] = indicator(row)
    return rows
