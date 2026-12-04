# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: server checks of the choice in the «Запаси» table (PRD-024).

Source of truth: docs/продажі/замовлення-покупця.md (section «Поведінка полів › ТЧ «Запаси»»).
"""

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_registry import save_check

SALES_ITEM_TYPES = ("stock", "service")


def _check_item(row, no):
    item = frappe.db.get_value("Item", row.item, ["name", "item_name", "is_group", "item_type", "disabled"], as_dict=True)
    if not item:
        return None
    if item.is_group:
        frappe.throw(f"Не можна вибрати групу „{item.name}“ (рядок {no})")
    if item.disabled:
        frappe.throw(f"Номенклатуру „{item.item_name}“ (рядок {no}) позначено на видалення")
    if item.item_type not in SALES_ITEM_TYPES:
        frappe.throw(f"Номенклатура „{item.item_name}“ (рядок {no}) не підходить для замовлення на продаж")
    return item


def _check_variant(row, item, no):
    from beeone_app.sales.doctype.customer_order.customer_order_lines_form import _variant_fits_item

    name, disabled = frappe.db.get_value("Item Variant", row.item_variant, ["variant_name", "disabled"])
    if not _variant_fits_item(row.item_variant, item.name):
        frappe.throw(f"Характеристика „{name}“ не належить номенклатурі „{item.item_name}“ (рядок {no})")
    if disabled:
        frappe.throw(f"Характеристику „{name}“ (рядок {no}) позначено на видалення")


def _check_batch(row, item, no):
    batch_item, batch_no, disabled = frappe.db.get_value("Item Batch", row.batch, ["item", "batch_no", "disabled"])
    if batch_item != item.name:
        frappe.throw(f"Партія „{batch_no}“ не належить номенклатурі „{item.item_name}“ (рядок {no})")
    if disabled:
        frappe.throw(f"Партію „{batch_no}“ (рядок {no}) позначено на видалення")


def _check_uom(row, item, no):
    """Check the unit, rewrite the factor of an Item UOM from the catalogue (a base unit keeps the entered one, PRD-023); return the base `UOM` of the unit."""
    if row.uom_doctype == "Item UOM":
        values = frappe.db.get_value("Item UOM", row.uom, ["item", "uom", "conversion_factor"], as_dict=True)
        if not values:
            return None
        uom_name = frappe.db.get_value("UOM", values.uom, "uom_name")
        if values.item != item.name:
            frappe.throw(f"Одиниця „{uom_name}“ не належить номенклатурі „{item.item_name}“ (рядок {no})")
        row.conversion_factor = values.conversion_factor or 1
        return values.uom
    return row.uom


def _check_row(row, no):
    if not row.item:
        return
    item = _check_item(row, no)
    if not item:
        return
    if row.item_variant:
        _check_variant(row, item, no)
    if row.batch:
        _check_batch(row, item, no)
    uom = _check_uom(row, item, no) if row.uom else None
    if uom and frappe.db.get_value("UOM", uom, "is_integer") and pricing._dec(row.qty) != pricing._dec(row.qty).to_integral_value() and not frappe.flags.get("in_migration_utp"):
        frappe.throw(f"Кількість у рядку {no} має бути цілою")
    if pricing._dec(row.reserve) > pricing._dec(row.qty):
        frappe.throw(f"Резерв у рядку {no} перевищує кількість")


@save_check
def check_inventory_rows(doc):
    for no, row in enumerate(doc.get("inventory") or [], start=1):
        _check_row(row, no)
