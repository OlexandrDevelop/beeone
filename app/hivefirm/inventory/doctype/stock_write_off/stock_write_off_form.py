# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Stock Write-off: behaviour of the header — creation, copy, kind, expense item, culprit, warehouse, stock count (SKL-037).

Source: docs/склад/списання-запасів.md (Поведінка полів › Шапка), алгоритм А16 (fill by the stock count, rows are SKL-041).
The visibility and the required flag of culprit / compensation_amount are in the DocType (depends_on, mandatory_depends_on).
"""

import frappe

from hivefirm.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Stock Write-off"
TABLE = "inventory"

# the default expense item of a kind; «to_expenses» has none
DEFAULT_EXPENSE_ITEM_TITLES = {
    "shortage": "Нестачі запасів",
    "spoilage": "Псування запасів",
}

CONFIRM_FILL_BY_COUNT = "Заповнити за інвентаризацією?"
CONFIRM_ORGANIZATION = "Склад, на який немає прав, буде очищено. Продовжити?"


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _setting(name):
    from hivefirm.company.settings import get_setting

    if not frappe.get_meta("HiveFirm Settings").has_field(name):
        return None
    return get_setting(name)


def _user_organization():
    return _user_default("organization") or _setting("default_organization")


def _main_warehouse():
    return _user_default("warehouse") or _setting("default_warehouse")


def _main_department():
    return _user_default("department") or _setting("default_department")


def _main_business_line():
    return _setting("default_business_line")


def _default_expense_item(kind):
    """The default expense item of the kind (by title), None for «to_expenses» or when it is not in the base."""
    title = DEFAULT_EXPENSE_ITEM_TITLES.get(kind)
    if not title:
        return None
    found = frappe.get_all(
        "Income Expense Item",
        filters={"title": title, "item_kind": "expense", "is_group": 0, "deletion_mark": 0},
        pluck="name",
        limit_page_length=1,
    )
    return found[0] if found else None


def _is_default_of_other_kind(item, kind):
    return any(
        _default_expense_item(other) == item for other in DEFAULT_EXPENSE_ITEM_TITLES if other != kind
    )


def _clear_foreign_bins(doc):
    """The bin of a row is cleared when it does not belong to the warehouse."""
    for row in _rows(doc):
        if row.get("bin") and frappe.db.get_value("Storage Bin", row.bin, "warehouse") != doc.get("warehouse"):
            row.bin = None


def _fill_by_stock_count(doc):
    """А16: the rows from the stock count (the algorithm belongs to SKL-041; it is called when it exists)."""
    try:
        from hivefirm.inventory.doctype.stock_write_off import stock_write_off_items_form as rows_form
    except ImportError:
        return
    fn = getattr(rows_form, "fill_by_stock_count", None)
    if fn:
        fn(doc)


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_stock_write_off(doc):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_organization()
    doc.warehouse = _main_warehouse()
    doc.department = _main_department()
    doc.business_line = _main_business_line()
    doc.culprit = None
    doc.compensation_amount = None
    doc.total_cost = None
    # on the basis of a stock count: the shortage, the organization and the warehouse come from it
    count = doc.get("stock_count")
    if count:
        doc.operation_kind = "shortage"
        values = frappe.db.get_value("Stock Count", count, ["organization", "warehouse", "department"], as_dict=True)
        if values:
            doc.organization = values.organization or doc.organization
            doc.warehouse = values.warehouse or doc.warehouse
            doc.department = values.department or doc.department
    else:
        doc.operation_kind = "to_expenses"
    doc.expense_item = _default_expense_item(doc.operation_kind)


@on_copy(DOCTYPE)
def on_copy_stock_write_off(doc, source):
    # the number is assigned at the first save; the kind and the culprit come from the original
    doc.name = None
    doc.operation_kind = source.get("operation_kind")
    doc.culprit = source.get("culprit")
    doc.total_cost = None
    if doc.get("culprit") and doc.get("operation_kind") != "shortage":
        doc.culprit = None
        doc.compensation_amount = None


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    kind = doc.get("operation_kind")
    item = doc.get("expense_item")
    # a manually chosen item stays; an empty one or the default of another kind is replaced
    if not item or _is_default_of_other_kind(item, kind):
        doc.expense_item = _default_expense_item(kind)
    if kind != "shortage":
        doc.culprit = None
        doc.compensation_amount = None


@on_change(DOCTYPE, "culprit")
def on_change_culprit(doc, row=None):
    # the amount is required by the DocType once the culprit is set; it is never prefilled (the commission defines it)
    if not doc.get("culprit"):
        doc.compensation_amount = None


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    # the stock in the picking is read for the new warehouse by the rows form (SKL-038)
    _clear_foreign_bins(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The warehouse the user has no rights to is cleared (RLS of the Business Unit)."""
    warehouse = doc.get("warehouse")
    if not warehouse or frappe.has_permission("Business Unit", "read", warehouse):
        return
    confirm(CONFIRM_ORGANIZATION, key="clear_organization_warehouse")
    doc.warehouse = None
    _clear_foreign_bins(doc)


@on_change(DOCTYPE, "stock_count")
def on_change_stock_count(doc, row=None):
    count = doc.get("stock_count")
    if not count:
        return
    values = frappe.db.get_value("Stock Count", count, ["organization", "warehouse"], as_dict=True)
    if values:
        doc.organization = values.organization or doc.get("organization")
        doc.warehouse = values.warehouse or doc.get("warehouse")
        _clear_foreign_bins(doc)
    if not _rows(doc):
        confirm(CONFIRM_FILL_BY_COUNT, key="fill_by_stock_count")
        _fill_by_stock_count(doc)
