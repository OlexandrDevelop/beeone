# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Stock Write-off: behaviour of the header — creation, copy, kind, expense item, culprit, warehouse, stock count (SKL-037).

Source: docs/склад/списання-запасів.md (Поведінка полів › Шапка), алгоритм А16 (fill by the stock count, rows are SKL-041).
The visibility and the required flag of culprit / compensation_amount are in the DocType (depends_on, mandatory_depends_on).
"""

import frappe

from hivefirm.core.choice import choice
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


# ---------------------------------------------------------------- rows «Запаси» and «Серійні номери» (SKL-038)
# Source: docs/склад/списання-запасів.md (Поведінка полів › ТЧ «Запаси», ТЧ «Серійні номери»).

SERIALS = "serial_numbers"
STOCK_ITEM_TYPES = ("stock",)


def _get(row, field, default=None):
    value = row.get(field) if hasattr(row, "get") else getattr(row, field, default)
    return default if value is None else value


def _set(row, field, value):
    if hasattr(row, "set"):
        row.set(field, value)
    else:
        setattr(row, field, value)


def _num(row, field, default=0.0):
    return float(_get(row, field, default) or default)


def _balance_sql(extra=""):
    return (
        "select {cols} from `tabStock In Warehouses` where warehouse = %s {extra} "
        "group by {group} having sum(case when direction = 'receipt' then qty else -qty end) > 0"
    ).replace("{extra}", extra)


def _bins_with_balance(warehouse, item):
    """Bins of the warehouse where the item has a non-zero balance."""
    if not warehouse or not item:
        return []
    rows = frappe.db.sql(
        _balance_sql("and item = %s and bin is not null and bin != ''").format(cols="bin", group="bin"),
        (warehouse, item),
    )
    return [r[0] for r in rows]


def _main_bin(warehouse):
    if not warehouse:
        return None
    found = frappe.get_all(
        "Storage Bin",
        filters={"warehouse": warehouse, "is_default": 1, "deletion_mark": 0},
        pluck="name",
        limit_page_length=1,
    )
    return found[0] if found else None


def _default_bin(doc, item):
    """The only bin with a balance of the item, otherwise the main bin of the warehouse."""
    bins = _bins_with_balance(doc.get("warehouse"), item)
    return bins[0] if len(bins) == 1 else _main_bin(doc.get("warehouse"))


def fill_row_by_item(doc, row):
    item = _get(row, "item")
    stock_uom = frappe.db.get_value("Item", item, "stock_uom") if item else None
    if not stock_uom:
        return
    for field in ("item_variant", "batch", "bin"):
        _set(row, field, None)
    _set(row, "uom_doctype", "UOM")
    _set(row, "uom", stock_uom)
    _set(row, "conversion_factor", 1)
    _set(row, "qty", 1)
    _set(row, "bin", _default_bin(doc, item))
    # `reason` is left as it is


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is not None:
        fill_row_by_item(doc, row)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    """The batch that does not belong to the item is cleared."""
    if row is None:
        return
    batch = _get(row, "batch")
    if batch and frappe.db.get_value("Item Batch", batch, "item") != _get(row, "item"):
        _set(row, "batch", None)


@on_change(DOCTYPE, "inventory.batch")
def on_change_batch(doc, row=None):
    if row is not None:
        _drop_foreign_serials(doc, row)


@on_change(DOCTYPE, "inventory.bin")
def on_change_bin(doc, row=None):
    if row is not None:
        _drop_foreign_serials(doc, row)


def _drop_foreign_serials(doc, row):
    """The serial numbers of the row must lie in its bin; the ones that do not are dropped with a notice."""
    bin_ = _get(row, "bin")
    if not bin_:
        return
    number = _get(row, "idx")
    kept, dropped = [], []
    for serial in list(doc.get(SERIALS) or []):
        if _get(serial, "inventory_row") == number and not _serial_in_place(doc, _get(serial, "serial_number"), bin_):
            dropped.append(serial)
        else:
            kept.append(serial)
    if dropped:
        doc.set(SERIALS, kept)
        frappe.msgprint("Серійні номери, яких немає в комірці, видалено з рядка", indicator="orange")


def _serial_count_hint(doc, row):
    number = _get(row, "idx")
    count = sum(1 for s in doc.get(SERIALS) or [] if _get(s, "inventory_row") == number)
    if not count:
        return
    expected = _num(row, "qty") * _num(row, "conversion_factor", 1.0)
    if abs(count - expected) > 1e-9:
        frappe.msgprint(
            f"Кількість серійних номерів ({count}) має збігатися з кількістю в рядку {number} ({expected:g})",
            indicator="orange",
        )


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is not None:
        _serial_count_hint(doc, row)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    """The factor comes from the catalog of the item units; the main unit has 1."""
    if row is None:
        return
    factor = 1.0
    if _get(row, "uom_doctype") == "Item UOM" and _get(row, "uom"):
        factor = float(frappe.db.get_value("Item UOM", row.uom, "conversion_factor") or 1)
    _set(row, "conversion_factor", factor)
    _serial_count_hint(doc, row)


# ---------------------------------------------------------------- picking and choices


def picking_items(doc):
    """Picking: only the items with a non-zero balance on the warehouse."""
    warehouse = doc.get("warehouse")
    if not warehouse:
        return []
    rows = frappe.db.sql(_balance_sql().format(cols="item", group="item, bin"), (warehouse,))
    return sorted({r[0] for r in rows})


def pick(doc, item, **kwargs):
    """Adds a row of the item with the balance of the warehouse (the main unit, 1 piece, the bin with the balance)."""
    if item not in picking_items(doc):
        return None
    row = doc.append(TABLE, {"item": item})
    fill_row_by_item(doc, row)
    return row


@choice(DOCTYPE, "inventory.item")
def item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", list(STOCK_ITEM_TYPES)]}


@choice(DOCTYPE, "inventory.bin")
def bin_choice(doc, row=None):
    filters = {"warehouse": doc.get("warehouse") or "", "deletion_mark": 0, "is_group": 0}
    item = _get(row, "item") if row is not None else None
    if item:
        filters["name"] = ["in", _bins_with_balance(doc.get("warehouse"), item) or [""]]
    return filters


def _serial_in_place(doc, serial_number, bin_=None):
    """True when the number is in stock on the warehouse (and in the bin)."""
    conditions = ["serial_number = %s", "warehouse = %s"]
    values = [serial_number, doc.get("warehouse")]
    if bin_:
        conditions.append("bin = %s")
        values.append(bin_)
    result = frappe.db.sql(
        "select coalesce(sum(case when direction = 'receipt' then qty else -qty end), 0) "
        f"from `tabSerial Numbers Stock` where {' and '.join(conditions)}",
        values,
    )
    return bool(result) and float(result[0][0]) > 0


@choice(DOCTYPE, "serial_numbers.serial_number")
def serial_number_choice(doc, row=None):
    number = _get(row, "inventory_row") if row is not None else None
    inventory = next((r for r in _rows(doc) if _get(r, "idx") == number), None)
    if inventory is None:
        return {"disabled": 0, "name": ["in", [""]]}
    bin_ = _get(inventory, "bin") or None
    filters = {"item": _get(inventory, "item"), "disabled": 0}
    taken = {_get(s, "serial_number") for s in doc.get(SERIALS) or [] if s is not row}
    names = [
        name
        for name in frappe.get_all("Serial Number", filters=filters, pluck="name")
        if name not in taken and _serial_in_place(doc, name, bin_)
    ]
    filters["name"] = ["in", names or [""]]
    return filters
