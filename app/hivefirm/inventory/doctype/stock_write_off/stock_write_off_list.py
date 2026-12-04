# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SKL-043: Stock Write-off list data (columns, filters) and the document form commands.

Source: docs/склад/списання-запасів.md (Форми, Введення на підставі).
"""

import frappe
from frappe.utils import cint

DOCTYPE = "Stock Write-off"
COST_RIGHT = "Бачити собівартість"
ORDER_BY = "posting_date desc, posting_time desc, name desc"
COLUMNS = [
    {"fieldname": "name", "label": "Number"},
    {"fieldname": "posting_date", "label": "Date"},
    {"fieldname": "operation_kind", "label": "Operation Kind"},
    {"fieldname": "warehouse", "label": "Warehouse"},
    {"fieldname": "expense_item", "label": "Expense Item"},
    {"fieldname": "total_cost", "label": "Cost"},
    {"fieldname": "responsible", "label": "Responsible"},
]
FIELDS = ["name", "posting_date", "posting_time", "operation_kind", "warehouse", "expense_item",
          "total_cost", "responsible", "docstatus"]
FILTER_FIELDS = ["warehouse", "operation_kind", "expense_item", "period", "only_mine"]
KINDS = {"shortage": "Нестача", "spoilage": "Псування", "to_expenses": "На витрати"}
NON_FIELD_FILTERS = ("period", "only_mine")

# tab «Товари»: the commands
ITEMS_COMMANDS = [
    {"name": "add_row", "label": "Додати"},
    {"name": "pick", "label": "Підбір"},
    {"name": "barcode_scanner", "label": "Сканер"},
    {"name": "serial_numbers", "label": "Серійні номери"},
    {"name": "fill_by_stock_count", "label": "Заповнити за інвентаризацією"},
]
# tab «Додатково»
EXTRA_FIELDS = ["stock_count", "culprit", "compensation_amount"]
# «Створити на підставі»
ISSUE_ORDER = {"doctype": "Warehouse Issue Order", "label": "Видатковий ордер"}


def can_see_cost(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or COST_RIGHT in frappe.get_roles(user)


def get_columns(show_cost=None):
    if show_cost is None:
        show_cost = can_see_cost()
    return [c for c in COLUMNS if show_cost or c["fieldname"] != "total_cost"]


def _filters(filters):
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    return dict(filters or {})


def _where(filters, warehouse=None, period=None, only_mine=0):
    where = {k: v for k, v in filters.items() if k not in NON_FIELD_FILTERS}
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
def get_list_data(filters=None, warehouse=None, operation_kind=None, expense_item=None, period=None, only_mine=0, limit=None):
    """Rows newest first; «Собівартість» is `total_cost` of posted documents, only with the right «Бачити собівартість»."""
    filters = _filters(filters)
    if operation_kind:
        filters["operation_kind"] = operation_kind
    if expense_item:
        filters["expense_item"] = expense_item
    period = frappe.parse_json(period) if isinstance(period, str) else (period or filters.get("period"))
    where = _where(filters, warehouse or filters.get("warehouse"), period, only_mine)
    data = frappe.get_list(
        DOCTYPE,
        filters=where,
        fields=FIELDS,
        order_by=ORDER_BY,
        limit_page_length=cint(limit) or 0,
    )
    show_cost = can_see_cost()
    for row in data:
        row["operation_kind_label"] = KINDS.get(row.operation_kind, row.operation_kind)
        if not show_cost or cint(row.docstatus) != 1:
            row["total_cost"] = None  # empty for unposted; hidden without the right
        if not show_cost:
            row.pop("total_cost", None)
    return {"columns": get_columns(show_cost), "data": data}


@frappe.whitelist()
def get_list_settings():
    return {"quick_filters": FILTER_FIELDS, "columns": get_columns(), "sort": ORDER_BY, "kind_labels": KINDS}


def _get(doc, key, default=None):
    value = doc.get(key) if hasattr(doc, "get") else getattr(doc, key, None)
    return default if value is None else value


def issue_order_available(doc):
    """«Створити на підставі › Видатковий ордер»: the warehouse of the document uses the order scheme and the document is posted."""
    if doc is None or cint(_get(doc, "docstatus", 0)) != 1 or not _get(doc, "warehouse"):
        return False
    return bool(cint(frappe.db.get_value("Business Unit", _get(doc, "warehouse"), "use_order_scheme")))


def form_meta(doc=None):
    return {
        "tabs": [
            {"name": "items", "label": "Товари", "commands": ITEMS_COMMANDS},
            {"name": "extra", "label": "Додатково", "fields": EXTRA_FIELDS},
        ],
        "items_commands": ITEMS_COMMANDS,
        "extra_fields": EXTRA_FIELDS,
        "create_based_on": [ISSUE_ORDER] if issue_order_available(doc) else [],
    }


@frappe.whitelist()
def get_form_meta(doc=None):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    return form_meta(doc)
