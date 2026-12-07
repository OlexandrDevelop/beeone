# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Service Act: save checks of the rows of «Послуги» (PRD-092).

Source of truth: docs/продажі/акт-виконаних-робіт.md (section «Поведінка полів › ТЧ «Послуги»»).
The arithmetic reuses the functions of `pricing.py` (PRD-023).
"""

from decimal import Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.service_act.service_act_registry import save_check
from beeone_app.sales.doctype.service_act.service_act_rows_form import (
    SERVICE_TYPES,
    TABLE,
    orders_with_item,
    variant_fits_item,
)

TOLERANCE = Decimal("0.01")
PERCENT_LIMIT = Decimal(100)


def _check_item(row, no):
    item = frappe.db.get_value("Item", row.item, ["name", "item_name", "is_group", "item_type"], as_dict=True)
    if item and (item.is_group or item.item_type not in SERVICE_TYPES):
        frappe.throw(f"Номенклатура „{item.item_name}“ (рядок {no}) не є послугою або роботою")
    return item


def _check_variant(row, item, no):
    if not variant_fits_item(row.item_variant, item.name):
        name = frappe.db.get_value("Item Variant", row.item_variant, "variant_name") or row.item_variant
        frappe.throw(f"Характеристика „{name}“ не належить номенклатурі „{item.item_name}“ (рядок {no})")


def _check_uom(row, item, no):
    """The unit belongs to the item; the factor of an Item UOM is rewritten from the catalogue."""
    if row.uom_doctype != "Item UOM":
        return
    values = frappe.db.get_value("Item UOM", row.uom, ["item", "uom", "conversion_factor"], as_dict=True)
    if not values:
        return
    if values.item != item.name:
        uom_name = frappe.db.get_value("UOM", values.uom, "uom_name") or values.uom
        frappe.throw(f"Одиниця „{uom_name}“ не належить номенклатурі „{item.item_name}“ (рядок {no})")
    row.conversion_factor = values.conversion_factor or 1


def _check_row_order(doc, row, item, no):
    order = frappe.db.get_value("Customer Order", row.row_order, ["name", "counterparty", "organization"], as_dict=True)
    if not order:
        return
    if order.counterparty != doc.counterparty:
        frappe.throw(f"Замовлення „{order.name}“ належить іншому контрагенту")
    # документ з 1С (перенесення й обмін): 1С дозволяє в реалізації за замовленням послугу, якої в замовленні немає
    if frappe.flags.get("in_migration_utp"):
        return
    if order.organization != doc.organization or order.name not in orders_with_item(
        item.name, order.counterparty, order.organization
    ):
        frappe.throw(f"Замовлення „{order.name}“ не містить номенклатуру „{item.item_name}“ (рядок {no})")


def _check_price(row, no):
    if pricing._dec(row.price) < 0:
        frappe.throw(f"Ціна у рядку {no} не може бути від'ємною")


def _check_percent(row, no):
    if abs(pricing._dec(row.discount_percent)) > PERCENT_LIMIT:
        frappe.throw(f"Відсоток знижки у рядку {no} поза діапазоном −100…100")


def _check_discount_amount(row, no):
    if pricing._dec(row.discount_amount) > pricing._amount_without_discount(row):
        frappe.throw(f"Сума знижки у рядку {no} більша за суму рядка")


def _check_amount(row, no):
    """A difference above 0,01 is rejected; a smaller one is corrected silently."""
    calculated = pricing._amount_without_discount(row) - pricing._dec(row.discount_amount)
    if abs(pricing._dec(row.amount) - calculated) > TOLERANCE:
        frappe.throw(f"Сума у рядку {no} не відповідає кількості й ціні")
    row.amount = float(calculated)


def _recount_vat(doc, row):
    """The VAT and the total of the row follow the checked amount (server recalculation)."""
    pricing._count_vat(doc, row)


@save_check
def check_service_rows(doc):
    rows = list(doc.get(TABLE) or [])
    for no, row in enumerate(rows, start=1):
        if row.item:
            item = _check_item(row, no)
            if item:
                if row.item_variant:
                    _check_variant(row, item, no)
                if row.uom:
                    _check_uom(row, item, no)
                if row.row_order:
                    _check_row_order(doc, row, item, no)
        _check_price(row, no)
        _check_percent(row, no)
        _check_discount_amount(row, no)
        _check_amount(row, no)
        if doc.get("vat_taxation") == "not_taxable" and row.vat_rate:
            if frappe.db.get_value("VAT Rate", row.vat_rate, "vat_kind") != "exempt":
                frappe.throw(f"У рядку {no} для документа без ПДВ допускається лише ставка „Без ПДВ“")
        _recount_vat(doc, row)
    pricing.recalc_totals(doc, (TABLE,))
