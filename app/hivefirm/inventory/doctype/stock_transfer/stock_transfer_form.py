# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Stock Transfer: behaviour of the header — creation, copy, kind, warehouses, department, expense item, date, totals (SKL-045).

Source: docs/склад/переміщення-запасів.md (Поведінка полів › Шапка), алгоритм А14 (retail price, rows are SKL-046).
"""

import frappe

from hivefirm.core.forms import confirm, on_change, on_copy, on_create, totals

DOCTYPE = "Stock Transfer"
TABLE = "inventory"

# decision of the document: the default expense item of a transfer to a department
DEFAULT_EXPENSE_ITEM_TITLE = "Господарські витрати"

CONFIRM_KIND = "Поля виду операції буде очищено. Продовжити?"
CONFIRM_DATE = "Дата змінилася. Перерахувати роздрібні ціни?"
CONFIRM_ORGANIZATION = "Склади, на які немає прав, буде очищено. Продовжити?"

DEPARTMENT_FIELDS = ("department", "expense_item", "business_line")
RETAIL_ROW_FIELDS = ("retail_price", "retail_amount")


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _user_organization():
    """The organization of the user (User Default), the constant default_organization is the fallback."""
    from hivefirm.company.settings import get_setting

    return _user_default("organization") or get_setting("default_organization")


def _main_business_line():
    from hivefirm.company.settings import get_setting

    value = get_setting("default_business_line") if frappe.get_meta("HiveFirm Settings").has_field("default_business_line") else None
    if value:
        return value
    lines = frappe.get_all(
        "Business Line", filters={"deletion_mark": 0}, pluck="name", order_by="creation asc", limit_page_length=1
    )
    return lines[0] if lines else None


def _main_warehouse():
    """The main warehouse of the user, otherwise the constant default_warehouse."""
    from hivefirm.company.settings import get_setting

    return _user_default("warehouse") or get_setting("default_warehouse")


def _main_retail_store():
    """The main retail store of the user: the main warehouse of the user when it is a retail store."""
    warehouse = _user_default("warehouse")
    if warehouse and frappe.db.get_value("Business Unit", warehouse, "unit_type") == "retail_store":
        return warehouse
    return None


def _default_expense_item():
    found = frappe.get_all(
        "Income Expense Item",
        filters={"title": DEFAULT_EXPENSE_ITEM_TITLE, "item_kind": "expense", "is_group": 0, "deletion_mark": 0},
        pluck="name",
        limit_page_length=1,
    )
    return found[0] if found else None


def _recalculate_retail(doc):
    """А14: the retail prices of the rows (the row algorithm belongs to SKL-046; it is called when it exists)."""
    if doc.get("operation_kind") != "to_retail":
        return
    try:
        from hivefirm.inventory.doctype.stock_transfer import stock_transfer_items_form as rows_form
    except ImportError:
        return
    fn = getattr(rows_form, "recalculate_retail_prices", None)
    if fn:
        fn(doc)


def _clear_bins(doc, field):
    for row in _rows(doc):
        if row.get(field):
            row.set(field, None)


def _filled_retail_rows(doc):
    return any(float(r.get(f) or 0) for r in _rows(doc) for f in RETAIL_ROW_FIELDS)


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_stock_transfer(doc):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.operation_kind = "between_warehouses"
    doc.organization = _user_organization()
    doc.warehouse_from = _main_warehouse()
    doc.warehouse_to = None
    doc.department = _user_default("department")
    doc.business_line = _main_business_line()
    # the expense item is set only for «to_department»
    doc.expense_item = _default_expense_item() if doc.operation_kind == "to_department" else None


@on_copy(DOCTYPE)
def on_copy_stock_transfer(doc, source):
    # the number is assigned at the first save; the kind, the warehouses and the rows come from the original
    doc.name = None
    doc.operation_kind = source.get("operation_kind")
    doc.warehouse_from = source.get("warehouse_from")
    doc.warehouse_to = source.get("warehouse_to")
    # bin_from is kept while the warehouse is the same as the bin's one
    for row in _rows(doc):
        if row.get("bin_from") and frappe.db.get_value("Storage Bin", row.bin_from, "warehouse") != doc.warehouse_from:
            row.bin_from = None


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    kind = doc.get("operation_kind")
    rows = _rows(doc)
    store = _main_retail_store() if kind == "to_retail" else None
    clearing = False
    if kind == "to_department":
        clearing = bool(doc.get("warehouse_to") or any(r.get("bin_to") for r in rows))
    else:
        if doc.get("department") or doc.get("expense_item"):
            clearing = True
        if kind == "between_warehouses" and _filled_retail_rows(doc):
            clearing = True
        if kind == "to_retail" and store and doc.get("warehouse_to") and doc.warehouse_to != store:
            clearing = True
    if clearing:
        confirm(CONFIRM_KIND, key="clear_kind_fields")

    if kind == "to_department":
        doc.warehouse_to = None
        _clear_bins(doc, "bin_to")
        doc.department = doc.get("department") or _user_default("department")
        doc.expense_item = doc.get("expense_item") or _default_expense_item()
        doc.business_line = doc.get("business_line") or _main_business_line()
        for r in rows:
            for field in RETAIL_ROW_FIELDS:
                r.set(field, 0)
        return
    for name in DEPARTMENT_FIELDS:
        doc.set(name, None)
    if kind == "to_retail":
        if store:
            if doc.get("warehouse_to") != store:
                doc.warehouse_to = store
                _clear_bins(doc, "bin_to")
        _recalculate_retail(doc)
    else:
        for r in rows:
            for field in RETAIL_ROW_FIELDS:
                r.set(field, 0)


@on_change(DOCTYPE, "warehouse_from")
def on_change_warehouse_from(doc, row=None):
    for r in _rows(doc):
        if r.get("bin_from") and frappe.db.get_value("Storage Bin", r.bin_from, "warehouse") != doc.get("warehouse_from"):
            r.bin_from = None


@on_change(DOCTYPE, "warehouse_to")
def on_change_warehouse_to(doc, row=None):
    _clear_bins(doc, "bin_to")
    _recalculate_retail(doc)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    if doc.get("operation_kind") != "to_retail":
        return
    confirm(CONFIRM_DATE, key="recalculate_retail_prices")
    _recalculate_retail(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The warehouses the user has no rights to are cleared (RLS of the Business Unit)."""
    denied = [
        name
        for name in ("warehouse_from", "warehouse_to")
        if doc.get(name) and not frappe.has_permission("Business Unit", "read", doc.get(name))
    ]
    if not denied:
        return
    confirm(CONFIRM_ORGANIZATION, key="clear_organization_warehouses")
    for name in denied:
        doc.set(name, None)
        _clear_bins(doc, "bin_from" if name == "warehouse_from" else "bin_to")


# ---------------------------------------------------------------- totals


@totals(DOCTYPE)
def calc_stock_transfer_totals(doc):
    if doc.get("operation_kind") == "to_retail":
        doc.retail_total = round(sum(float(r.get("retail_amount") or 0) for r in _rows(doc)), 2)
    else:
        doc.retail_total = 0
