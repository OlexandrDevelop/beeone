# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: «При зміні» of the calculating columns of the «Запаси» table and the totals (PRD-023)."""

import frappe

from hivefirm.core.forms import on_change, totals
from hivefirm.sales.doctype.customer_order import pricing
from hivefirm.sales.platform import SALES_PRICE_EDITOR_ROLE

DOCTYPE = "Customer Order"
NO_PRICE_RIGHT = "Немає права змінювати ціни в документах продажу"


def _cap_reserve(row):
    qty = pricing._dec(pricing._get(row, "qty"))
    if pricing._dec(pricing._get(row, "reserve")) > qty:
        pricing._set(row, "reserve", float(qty))


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is None:
        return
    pricing.recalc_row(doc, row)
    _cap_reserve(row)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is None:
        return
    old_factor = pricing._dec(pricing._get(row, "conversion_factor", 1)) or pricing.Decimal(1)
    factor = pricing.Decimal(1)
    if pricing._get(row, "uom_doctype") == "Item UOM" and pricing._get(row, "uom"):
        factor = pricing._dec(frappe.db.get_value("Item UOM", row.uom, "conversion_factor")) or factor
    pricing._set(row, "conversion_factor", float(factor))
    if pricing._get(doc, "price_type"):
        price, warning = pricing.price_for_row(doc, row)
        if warning:
            frappe.msgprint(warning, indicator="orange")
    else:
        price = float(pricing._round2(pricing._dec(pricing._get(row, "price")) * factor / old_factor))
    pricing._set(row, "price", price)
    pricing._set(row, "reserve", float(pricing._dec(pricing._get(row, "reserve")) * old_factor / factor))
    pricing.recalc_row(doc, row)
    _cap_reserve(row)


@on_change(DOCTYPE, "inventory.price")
def on_change_price(doc, row=None):
    if row is None:
        return
    if SALES_PRICE_EDITOR_ROLE not in frappe.get_roles():
        frappe.throw(NO_PRICE_RIGHT, exc=frappe.PermissionError)
    pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.discount_percent")
def on_change_discount_percent(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.vat_rate")
def on_change_vat_rate(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.amount")
def on_change_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_amount(row, doc)


@on_change(DOCTYPE, "inventory.discount_amount")
def on_change_discount_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_discount_amount(row, doc)


@on_change(DOCTYPE, "inventory.vat_amount")
def on_change_vat_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_vat_amount(row, doc)


@totals(DOCTYPE)
def calc_customer_order_totals(doc):
    pricing.renumber(doc)
    pricing.recalc_totals(doc)
