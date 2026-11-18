# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Stock Transfer: behaviour of the header — creation, copy, kind, warehouses, department, expense item, date, totals (SKL-045)
and of the «Запаси» / «Серійні номери» rows — bins, quantity, unit, retail price А14 (SKL-046).

Source: docs/склад/переміщення-запасів.md (Поведінка полів › Шапка, ТЧ «Запаси», ТЧ «Серійні номери»), алгоритм А14.
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import confirm, on_change, on_copy, on_create, totals
from hivefirm.sales.doctype.customer_order import pricing

DOCTYPE = "Stock Transfer"
TABLE = "inventory"
SERIALS = "serial_numbers"
STOCK_ITEM_TYPES = ("stock", "bundle")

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
    """А14: the retail prices of the rows of a «to_retail» document."""
    if doc.get("operation_kind") != "to_retail":
        return
    recalculate_retail_prices(doc)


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


# ---------------------------------------------------------------- rows: А14


def _num(row, field, default=0.0):
    return float(pricing._get(row, field, default) or default)


def retail_price_for_row(doc, row):
    """А14: price of the retail price type of the receiving warehouse on `posting_date`, in the unit of the row; None if not set."""
    warehouse = doc.get("warehouse_to")
    price_type = frappe.db.get_value("Business Unit", warehouse, "retail_price_type") if warehouse else None
    item = pricing._get(row, "item")
    if not price_type or not item:
        return None
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    price = pricing._register_price(price_type, item, pricing._get(row, "item_variant"), date)
    if price is None:
        return None
    price *= pricing._dec(pricing._get(row, "conversion_factor", 1)) or pricing.Decimal(1)
    return float(pricing._round2(price))


def _set_retail_amount(row):
    pricing._set(row, "retail_amount", round(_num(row, "qty") * _num(row, "retail_price"), 2))


def recalculate_retail_row(doc, row):
    """А14 for one row; a price that is not set leaves the price at 0 with a warning."""
    price = retail_price_for_row(doc, row)
    if price is None:
        price = 0.0
        if pricing._get(row, "item"):
            name = frappe.db.get_value("Item", row.item, "item_name") or row.item
            frappe.msgprint(f"Не встановлено роздрібну ціну для «{name}»", indicator="orange")
    pricing._set(row, "retail_price", price)
    _set_retail_amount(row)


def recalculate_retail_prices(doc):
    for row in _rows(doc):
        recalculate_retail_row(doc, row)


# ---------------------------------------------------------------- rows: bins


def _bins_with_balance(warehouse, item):
    """Bins of the warehouse where the item has a non-zero balance."""
    if not warehouse or not item:
        return []
    rows = frappe.db.sql(
        "select bin from `tabStock In Warehouses` where warehouse = %s and item = %s and bin is not null and bin != '' "
        "group by bin having sum(case when direction = 'receipt' then qty else -qty end) > 0",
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


def _bin_from_for(doc, item):
    bins = _bins_with_balance(doc.get("warehouse_from"), item)
    return bins[0] if len(bins) == 1 else _main_bin(doc.get("warehouse_from"))


# ---------------------------------------------------------------- rows: on change


def fill_row_by_item(doc, row):
    item = pricing._get(row, "item")
    stock_uom = frappe.db.get_value("Item", item, "stock_uom") if item else None
    if not stock_uom:
        return
    for field in ("item_variant", "batch", "bin_from", "bin_to"):
        pricing._set(row, field, None)
    pricing._set(row, "uom_doctype", "UOM")
    pricing._set(row, "uom", stock_uom)
    pricing._set(row, "conversion_factor", 1)
    pricing._set(row, "qty", 1)
    pricing._set(row, "bin_from", _bin_from_for(doc, item))
    pricing._set(row, "bin_to", _main_bin(doc.get("warehouse_to")))
    if doc.get("operation_kind") == "to_retail":
        recalculate_retail_row(doc, row)


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is not None:
        fill_row_by_item(doc, row)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    if row is None:
        return
    batch = pricing._get(row, "batch")
    if batch and frappe.db.get_value("Item Batch", batch, "item") != pricing._get(row, "item"):
        pricing._set(row, "batch", None)
    if doc.get("operation_kind") == "to_retail":
        recalculate_retail_row(doc, row)


@on_change(DOCTYPE, "inventory.bin_from")
def on_change_bin_from(doc, row=None):
    """The serial numbers of the row must lie in the new bin; the ones that do not are dropped with a notice."""
    if row is None or not pricing._get(row, "bin_from"):
        return
    number = pricing._get(row, "idx")
    kept, dropped = [], []
    for serial in list(doc.get(SERIALS) or []):
        if pricing._get(serial, "inventory_row") == number and not _serial_in_place(
            doc, pricing._get(serial, "serial_number"), pricing._get(row, "bin_from")
        ):
            dropped.append(serial)
        else:
            kept.append(serial)
    if dropped:
        doc.set(SERIALS, kept)
        frappe.msgprint("Серійні номери, яких немає в комірці, видалено з рядка", indicator="orange")


def _serial_count_hint(doc, row):
    number = pricing._get(row, "idx")
    count = sum(1 for s in doc.get(SERIALS) or [] if pricing._get(s, "inventory_row") == number)
    if not count:
        return
    expected = _num(row, "qty") * (_num(row, "conversion_factor", 1.0))
    if abs(count - expected) > 1e-9:
        frappe.msgprint(
            f"Кількість серійних номерів ({count}) має збігатися з кількістю в рядку {number} ({expected:g})",
            indicator="orange",
        )


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is None:
        return
    _set_retail_amount(row)
    _serial_count_hint(doc, row)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is None:
        return
    old = pricing._dec(pricing._get(row, "conversion_factor", 1)) or pricing.Decimal(1)
    factor = pricing.Decimal(1)
    if pricing._get(row, "uom_doctype") == "Item UOM" and pricing._get(row, "uom"):
        factor = pricing._dec(frappe.db.get_value("Item UOM", row.uom, "conversion_factor")) or factor
    pricing._set(row, "conversion_factor", float(factor))
    if doc.get("operation_kind") == "to_retail":
        price = retail_price_for_row(doc, row)
        if price is None:  # no price in the register: scale the one in the row
            price = float(pricing._round2(pricing._dec(pricing._get(row, "retail_price")) * factor / old))
        pricing._set(row, "retail_price", price)
        _set_retail_amount(row)
    _serial_count_hint(doc, row)


@on_change(DOCTYPE, "inventory.retail_price")
def on_change_retail_price(doc, row=None):
    if row is not None:
        _set_retail_amount(row)


@on_change(DOCTYPE, "inventory.retail_amount")
def on_change_retail_amount(doc, row=None):
    """A manual amount gives the price back: round(amount / qty, 2)."""
    if row is None:
        return
    qty = _num(row, "qty")
    if qty:
        pricing._set(row, "retail_price", round(_num(row, "retail_amount") / qty, 2))


@on_copy(DOCTYPE)
def on_copy_rows(doc, source):
    """A copy keeps bin_from only for the same warehouse of the sender; serial numbers are not copied."""
    if doc.get("warehouse_from") != source.get("warehouse_from"):
        _clear_bins(doc, "bin_from")
    doc.set(SERIALS, [])


# ---------------------------------------------------------------- rows: choices


def picking_items(doc):
    """Picking: only the items with a non-zero balance on the sending warehouse."""
    warehouse = doc.get("warehouse_from")
    if not warehouse:
        return []
    rows = frappe.db.sql(
        "select item from `tabStock In Warehouses` where warehouse = %s group by item, bin "
        "having sum(case when direction = 'receipt' then qty else -qty end) > 0",
        (warehouse,),
    )
    return sorted({r[0] for r in rows})


WAREHOUSE_TYPES = ("warehouse", "retail_store")


@choice(DOCTYPE, "warehouse_from", message="Структурна одиниця „{значення}“ не є складом")
def warehouse_from_choice(doc, row=None):
    return {"unit_type": ["in", list(WAREHOUSE_TYPES)], "deletion_mark": 0}


@choice(DOCTYPE, "warehouse_to", message="Структурна одиниця „{значення}“ не є складом")
def warehouse_to_choice(doc, row=None):
    types = ["retail_store"] if doc.get("operation_kind") == "to_retail" else list(WAREHOUSE_TYPES)
    return {"unit_type": ["in", types], "deletion_mark": 0}


@choice(DOCTYPE, "department", message="Структурна одиниця „{значення}“ не є підрозділом")
def department_choice(doc, row=None):
    return {"unit_type": "department", "deletion_mark": 0}


@choice(DOCTYPE, "expense_item", message="Стаття „{значення}“ не є статтею витрат")
def expense_item_choice(doc, row=None):
    return {"item_kind": "expense", "deletion_mark": 0}


@choice(DOCTYPE, "inventory.item", message="Номенклатура „{значення}“ не є запасом")
def item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", list(STOCK_ITEM_TYPES)]}


@choice(DOCTYPE, "inventory.item_variant", message="Характеристика „{значення}“ не належить номенклатурі")
def item_variant_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    return {"disabled": 0, "item": item} if item else {"disabled": 0}


@choice(DOCTYPE, "inventory.batch", message="Партія „{значення}“ не належить номенклатурі або не має залишку")
def batch_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    if not item or not doc.get("warehouse_from"):
        return {"disabled": 0}
    result = frappe.db.sql(
        "select batch from `tabStock` where warehouse = %s and item = %s and coalesce(batch, '') <> '' "
        "group by batch having sum(qty) > 0",
        (doc.get("warehouse_from"), item),
    )
    return {"disabled": 0, "item": item, "name": ["in", [r[0] for r in result] or [""]]}


@choice(DOCTYPE, "inventory.uom")
def uom_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    if not item:
        return {"name": ["in", [""]]}
    return {"item": item}


@choice(DOCTYPE, "inventory.bin_from", message="Комірка „{значення}“ не належить складу-відправнику або не має залишку")
def bin_from_choice(doc, row=None):
    filters = {"warehouse": doc.get("warehouse_from") or "", "deletion_mark": 0, "is_group": 0}
    item = pricing._get(row, "item") if row is not None else None
    if item:
        filters["name"] = ["in", _bins_with_balance(doc.get("warehouse_from"), item) or [""]]
    return filters


@choice(DOCTYPE, "inventory.bin_to", message="Комірка „{значення}“ не належить складу-отримувачу")
def bin_to_choice(doc, row=None):
    return {"warehouse": doc.get("warehouse_to") or "", "deletion_mark": 0, "is_group": 0}


def _serial_in_place(doc, serial_number, bin_=None):
    """True when the number is in stock on the sending warehouse (and in the bin)."""
    conditions = ["serial_number = %s", "warehouse = %s"]
    values = [serial_number, doc.get("warehouse_from")]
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
    number = pricing._get(row, "inventory_row") if row is not None else None
    inventory = next((r for r in _rows(doc) if pricing._get(r, "idx") == number), None)
    if inventory is None:
        return {"disabled": 0, "name": ["in", [""]]}
    bin_ = pricing._get(inventory, "bin_from") or None
    filters = {"item": pricing._get(inventory, "item"), "disabled": 0}
    taken = {pricing._get(s, "serial_number") for s in doc.get(SERIALS) or [] if s is not row}
    names = [
        name
        for name in frappe.get_all("Serial Number", filters=filters, pluck="name")
        if name not in taken and _serial_in_place(doc, name, bin_)
    ]
    filters["name"] = ["in", names or [""]]
    return filters


# ---------------------------------------------------------------- availability of the order buttons (SKL-050)
# «Створити на підставі › Видатковий ордер / Прибутковий ордер»: the records are registered by SKL-072 and SKL-064.


def issue_order_available(doc):
    """The sender is an order warehouse, the document is posted and some of it is not shipped yet."""
    from hivefirm.inventory.doctype.stock_transfer.stock_transfer import transfer_shipping_status

    return transfer_shipping_status(doc) == "Не відвантажено"


def receipt_order_available(doc):
    """The receiver is an order warehouse, the document is posted and some of it is not received yet."""
    from hivefirm.inventory.doctype.stock_transfer.stock_transfer import transfer_receipt_status

    return transfer_receipt_status(doc) == "Не отримано"
