# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: server checks of the rows of «Товари» and «Послуги» on save (PRD-042, T-2760).

Source of truth: docs/продажі/рахунок-на-оплату.md (section «Поведінка полів › ТЧ «Товари»», «ТЧ «Послуги»»).
The arithmetic reuses `customer_order.pricing`; the rows have no batch and no reserve. Each table is checked with its
own row numbers; a service in «Товари» or a good in «Послуги» is refused.
"""

from decimal import Decimal

import frappe
from frappe import _

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_registry import save_check

TOLERANCE = Decimal("0.01")
PERCENT_LIMIT = Decimal(100)
INVOICE_ITEM_TYPES = ("stock", "service", "work", "bundle")
TABLES = (pricing.TABLE, pricing.SERVICES)
WRONG_TABLE = {
    pricing.TABLE: "Номенклатура „{0}“ (рядок {1}) є послугою: послуги вносять у табличну частину „Послуги“",
    pricing.SERVICES: "Номенклатура „{0}“ (рядок {1} списку „Послуги“) не є послугою: товари вносять у табличну частину „Товари“",
}


def _rows(doc, table=pricing.TABLE):
    return list(doc.get(table) or [])


def _variant_fits_item(variant, item):
    from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_items_form import (
        _variant_fits_item as fits,
    )

    return fits(variant, item)


def _check_item(row, no, table=pricing.TABLE):
    from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_items_form import TABLE_ITEM_TYPES

    item = frappe.db.get_value("Item", row.item, ["name", "item_name", "is_group", "item_type", "disabled"], as_dict=True)
    if not item:
        return None
    if item.is_group or item.disabled or item.item_type not in INVOICE_ITEM_TYPES:
        frappe.throw(_("Номенклатура „{0}“ (рядок {1}) не може бути в рахунку").format(item.item_name, no))
    if item.item_type not in TABLE_ITEM_TYPES[table]:
        frappe.throw(_(WRONG_TABLE[table]).format(item.item_name, no))
    return item


def _check_variant(row, item, no):
    if not _variant_fits_item(row.item_variant, item.name):
        name = frappe.db.get_value("Item Variant", row.item_variant, "variant_name") or row.item_variant
        frappe.throw(_("Характеристика „{0}“ не належить номенклатурі „{1}“ (рядок {2})").format(name, item.item_name, no))


def _check_uom(row, item, no):
    """The unit is the base one or owned by the item; the factor of an owned unit is rewritten from the catalogue."""
    if row.get("uom_doctype") != "Item UOM":
        return
    values = frappe.db.get_value("Item UOM", row.uom, ["item", "uom", "conversion_factor"], as_dict=True)
    if not values:
        return
    if values.item != item.name:
        uom_name = frappe.db.get_value("UOM", values.uom, "uom_name") or values.uom
        frappe.throw(_("Одиниця „{0}“ не належить номенклатурі „{1}“ (рядок {2})").format(uom_name, item.item_name, no))
    row.conversion_factor = values.conversion_factor or 1


def _check_item_rows(doc, table=pricing.TABLE):
    for no, row in enumerate(_rows(doc, table), start=1):
        if not row.get("item"):
            continue
        item = _check_item(row, no, table)
        if not item:
            continue
        if row.get("item_variant"):
            _check_variant(row, item, no)
        if row.get("uom"):
            _check_uom(row, item, no)


def _check_price(rows):
    for no, row in enumerate(rows, start=1):
        if pricing._dec(row.price) < 0:
            frappe.throw(_("Ціна у рядку {0} не може бути від'ємною").format(no))


def _check_percent(rows):
    for no, row in enumerate(rows, start=1):
        if abs(pricing._dec(row.discount_percent)) > PERCENT_LIMIT:
            frappe.throw(_("Відсоток знижки у рядку {0} поза діапазоном −100…100").format(no))


def _check_discount_amount(rows):
    for no, row in enumerate(rows, start=1):
        if pricing._dec(row.discount_amount) > pricing._amount_without_discount(row):
            frappe.throw(_("Сума знижки у рядку {0} більша за суму рядка").format(no))


def _check_amount(rows):
    """A difference above 0,01 is rejected; a smaller one is corrected silently."""
    for no, row in enumerate(rows, start=1):
        calculated = pricing._amount_without_discount(row) - pricing._dec(row.discount_amount)
        if abs(pricing._dec(row.amount) - calculated) > TOLERANCE:
            frappe.throw(_("Сума у рядку {0} не відповідає кількості й ціні").format(no))
        row.amount = float(calculated)


def _calculated_vat(doc, row) -> Decimal:
    amount = pricing._dec(row.amount)
    rate = pricing._vat_rate(row)
    if doc.amount_includes_vat:
        return pricing._round2(amount * rate / (100 + rate))
    return pricing._round2(amount * rate / 100)


def _check_vat_amount(doc, rows):
    """The deviations of the rows together may not exceed 0,01 per row of the table."""
    total = Decimal(0)
    first = None
    for no, row in enumerate(rows, start=1):
        deviation = abs(pricing._dec(row.vat_amount) - _calculated_vat(doc, row))
        if deviation and first is None:
            first = no
        total += deviation
    if rows and total > TOLERANCE * len(rows):
        frappe.throw(_("Сума ПДВ у рядку {0} не відповідає ставці").format(first))


def _check_vat_rate(doc, rows):
    if doc.get("vat_taxation") != "not_taxable":
        return
    for no, row in enumerate(rows, start=1):
        if row.get("vat_rate") and frappe.db.get_value("VAT Rate", row.vat_rate, "vat_kind") != "exempt":
            frappe.throw(_("У рядку {0} для документа без ПДВ допускається лише ставка „Без ПДВ“").format(no))


def _recompute_totals(doc, rows):
    """Row `total` and the totals of the header follow the checked rows silently."""
    for row in rows:
        amount = pricing._dec(row.amount)
        row.total = float(amount if doc.amount_includes_vat else amount + pricing._dec(row.vat_amount))
    pricing.recalc_totals(doc)


@save_check
def check_inventory_rows(doc):
    # «Товари» and «Послуги» are checked the same way, each with its own row numbers (T-2760)
    for table in TABLES:
        rows = _rows(doc, table)
        _check_item_rows(doc, table)
        _check_price(rows)
        _check_percent(rows)
        _check_discount_amount(rows)
        _check_amount(rows)
        _check_vat_amount(doc, rows)
        _check_vat_rate(doc, rows)
    _recompute_totals(doc, [row for table in TABLES for row in _rows(doc, table)])
