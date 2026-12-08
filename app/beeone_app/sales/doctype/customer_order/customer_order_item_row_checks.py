# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: server checks of the choice in the «Товари» and «Послуги» tables (PRD-024, T-2755).

Source of truth: docs/продажі/замовлення-покупця.md (section «Поведінка полів › ТЧ «Товари»», «ТЧ «Послуги»»).
"""

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_registry import save_check

SALES_ITEM_TYPES = ("stock", "service")
TABLE_TYPES = {pricing.TABLE: ("stock",), pricing.SERVICES: ("service",)}
WRONG_TABLE = {
    pricing.TABLE: "Номенклатура „{name}“ (рядок {no}) є послугою: послуги вносять у табличну частину „Послуги“",
    pricing.SERVICES: "Номенклатура „{name}“ (рядок {no} списку „Послуги“) не є послугою: товари вносять у табличну частину „Товари“",
}


def _check_item(row, no, table=pricing.TABLE):
    item = frappe.db.get_value("Item", row.item, ["name", "item_name", "is_group", "item_type", "disabled"], as_dict=True)
    if not item:
        return None
    if item.is_group:
        frappe.throw(f"Не можна вибрати групу „{item.name}“ (рядок {no})")
    if item.disabled:
        frappe.throw(f"Номенклатуру „{item.item_name}“ (рядок {no}) позначено на видалення")
    if item.item_type not in SALES_ITEM_TYPES:
        frappe.throw(f"Номенклатура „{item.item_name}“ (рядок {no}) не підходить для замовлення на продаж")
    if item.item_type not in TABLE_TYPES[table]:
        frappe.throw(WRONG_TABLE[table].format(name=item.item_name, no=no))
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


def _check_row(row, no, table=pricing.TABLE):
    if not row.item:
        return
    item = _check_item(row, no, table)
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
    for table in pricing.SALE_TABLES:
        for no, row in enumerate(doc.get(table) or [], start=1):
            _check_row(row, no, table)
    # a service has no reserve and no batch (the columns are not shown in «Послуги»)
    for row in doc.get(pricing.SERVICES) or []:
        row.reserve = 0
        row.batch = None
