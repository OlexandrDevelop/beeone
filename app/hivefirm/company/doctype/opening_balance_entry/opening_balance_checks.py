# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry: server checks of the «Запаси» table on save (KOM-195).

Source: docs/компанія/введення-початкових-залишків.md (ТЧ «Запаси» › Перевірки при записі).
"""

import frappe
from frappe.utils import flt

from hivefirm.company.doctype.opening_balance_entry.opening_balance_calc import _round2

AMOUNT_TOLERANCE = 0.01


def _title(doctype, name, field):
    return (frappe.db.get_value(doctype, name, field) if name else None) or name


def _item_name(item):
    return _title("Item", item, "item_name")


def check_inventory_on_save(doc):
    """Rows of «Запаси» agree with the catalogs; the first error in the order of the rows stops the save."""
    if doc.get("operation_kind") != "inventory":
        return
    for row in doc.get("inventory") or []:
        n = row.idx
        item = row.item
        if not item:
            continue  # the empty column is a check of posting (KOM-196)
        _check_item(row, n)
        _check_variant(row, n)
        _check_batch(row, n)
        _check_bin(doc, row, n)
        _check_uom_and_factor(row, n)
        _check_amounts(row, n)


def _check_item(row, n):
    if frappe.db.get_value("Item", row.item, "item_type") != "stock":
        frappe.throw(f"Номенклатура «{_item_name(row.item)}» (рядок {n}) не є запасом")


def _check_variant(row, n):
    if row.item_variant and frappe.db.get_value("Item Variant", row.item_variant, "item") != row.item:
        variant = _title("Item Variant", row.item_variant, "variant_name")
        frappe.throw(f"Характеристика «{variant}» не належить номенклатурі «{_item_name(row.item)}» (рядок {n})")


def _check_batch(row, n):
    if row.batch and frappe.db.get_value("Item Batch", row.batch, "item") != row.item:
        batch = _title("Item Batch", row.batch, "batch_no")
        frappe.throw(f"Партія «{batch}» не належить номенклатурі «{_item_name(row.item)}» (рядок {n})")


def _check_bin(doc, row, n):
    if row.bin and frappe.db.get_value("Storage Bin", row.bin, "warehouse") != doc.business_unit:
        cell = _title("Storage Bin", row.bin, "title")
        warehouse = _title("Business Unit", doc.business_unit, "title")
        frappe.throw(f"Комірка «{cell}» не належить складу «{warehouse}» (рядок {n})")


def _catalog_unit(row):
    """(found, uom, factor, display name) of the unit of the row among the units of the item."""
    stock_uom = frappe.db.get_value("Item", row.item, "stock_uom")
    if row.uom_doctype == "Item UOM":
        packing = frappe.db.get_value(
            "Item UOM", row.uom, ["item", "uom", "conversion_factor", "disabled"], as_dict=True
        )
        if packing and packing.item == row.item and not packing.disabled:
            return True, packing.uom, flt(packing.conversion_factor) or 1
        return False, None, None
    if row.uom == stock_uom:
        return True, stock_uom, 1
    return False, None, None


def _check_uom_and_factor(row, n):
    if not row.uom:
        return
    found, uom, factor = _catalog_unit(row)
    if not found:
        name = _title(row.uom_doctype or "UOM", row.uom, "uom_name")
        frappe.throw(f"Одиниця «{name}» не належить номенклатурі «{_item_name(row.item)}» (рядок {n})")
    row.conversion_factor = factor  # silently overwritten from the catalog
    if frappe.db.get_value("UOM", uom, "is_integer") and flt(row.qty) != int(flt(row.qty)):
        frappe.throw(f"Кількість у рядку {n} має бути цілою")


def _check_amounts(row, n):
    qty, price, amount = flt(row.qty), flt(row.price), flt(row.amount)
    if price < 0:
        frappe.throw(f"Ціна у рядку {n} не може бути від'ємною")
    if amount < 0:
        frappe.throw(f"Сума у рядку {n} не може бути від'ємною")
    if abs(amount - _round2(qty * price)) <= AMOUNT_TOLERANCE + 1e-9:
        return
    if qty and price == _round2(amount / qty):
        return  # the amount was changed by hand: the price follows from it (А1)
    frappe.throw(f"Сума в рядку {n} не відповідає кількості й ціні")
