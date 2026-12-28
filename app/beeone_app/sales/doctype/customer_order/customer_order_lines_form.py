# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: «При зміні» of the calculating columns of the «Товари» and «Послуги» tables and the totals (PRD-023).

The rows of «Послуги» (`services`, T-2755) are counted by the same handlers as «Товари» (`inventory`); they have no
reserve and no batch. «Товари» take only stock items, «Послуги» only services (the choice below, the server check in
`customer_order_item_row_checks.py`).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, totals
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.platform import SALES_PRICE_EDITOR_ROLE

DOCTYPE = "Customer Order"
NO_PRICE_RIGHT = "Немає права змінювати ціни в документах продажу"


def _apply_auto_discounts(doc):
    """Automatic discounts (PRD-025, CIN-05) go to the rows after every change of a calculating column."""
    from beeone_app.pricing.discount_engine import apply_automatic_discounts

    apply_automatic_discounts(doc)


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
    _apply_auto_discounts(doc)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is None:
        return
    old_factor = pricing._dec(pricing._get(row, "conversion_factor", 1)) or pricing.Decimal(1)
    factor = pricing.Decimal(1)
    if pricing._get(row, "uom_doctype") == "Item UOM" and pricing._get(row, "uom"):
        factor = pricing._dec(frappe.db.get_value("Item UOM", pricing._get(row, "uom"), "conversion_factor")) or factor
    pricing._set(row, "conversion_factor", float(factor))
    # the price of the row follows the factor: a typed price is not lost; the register is read only for an empty price
    price = float(pricing._round2(pricing._dec(pricing._get(row, "price")) * factor / old_factor))
    if not price and pricing._get(doc, "price_type"):
        price, _warning = pricing.price_for_row(doc, row)
    pricing._set(row, "price", price)
    pricing._set(row, "reserve", float(pricing._dec(pricing._get(row, "reserve")) * old_factor / factor))
    pricing.recalc_row(doc, row)
    _cap_reserve(row)
    _apply_auto_discounts(doc)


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
    for table in pricing.SALE_TABLES:
        pricing.renumber(doc, table)
    pricing.recalc_totals(doc)


# ---------------------------------------------------------------- PRD-024: item, variant, reserve, copy


def _exempt_vat_rate():
    return frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")


def _variant_fits_item(variant, item):
    values = frappe.db.get_value("Item Variant", variant, ["item", "item_category"], as_dict=True)
    if not values:
        return False
    if values.item:
        return values.item == item
    category = frappe.db.get_value("Item", item, "category")
    return bool(values.item_category) and values.item_category == category


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is None:
        return
    item = pricing._get(row, "item")
    if not item:
        return
    values = frappe.db.get_value("Item", item, ["stock_uom", "vat_rate"], as_dict=True)
    if not values:
        return
    from beeone_app.products.platform import get_document_uom
    doc_uom = get_document_uom(item)
    pricing._set(row, "uom_doctype", doc_uom["uom_doctype"])
    pricing._set(row, "uom", doc_uom["uom"])
    pricing._set(row, "conversion_factor", doc_uom["conversion_factor"])
    if not pricing._dec(pricing._get(row, "qty")):
        pricing._set(row, "qty", 1)
    variant = pricing._get(row, "item_variant")
    if variant and not _variant_fits_item(variant, item):
        pricing._set(row, "item_variant", None)
    pricing._set(row, "batch", None)
    pricing._set(row, "content", None)
    vat_rate = values.vat_rate
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        vat_rate = _exempt_vat_rate() or vat_rate
    pricing._set(row, "vat_rate", vat_rate)
    price, warning = pricing.price_for_row(doc, row)
    if warning:
        frappe.msgprint(warning, indicator="orange")
    pricing._set(row, "price", price)
    # the discount of the header (the type of the contract, the card) goes to the new row (docs/ціноутворення/види-знижок.md)
    from beeone_app.sales.doctype.customer_order.customer_order_prices_form import current_discount_percent

    percent = float(current_discount_percent(doc))
    if percent:
        pricing._set(row, "discount_percent", percent)
    pricing.recalc_row(doc, row)
    _cap_reserve(row)
    _apply_auto_discounts(doc)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    if row is None:
        return
    if pricing._get(doc, "price_type"):
        price, warning = pricing.price_for_row(doc, row)
        if warning:
            frappe.msgprint(warning, indicator="orange")
        pricing._set(row, "price", price)
    pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.reserve")
def on_change_reserve(doc, row=None):
    if row is None:
        return
    if pricing._dec(pricing._get(row, "reserve")) > 0 and not pricing._get(doc, "reserve_warehouse"):
        warehouse = frappe.db.get_value("User Default", {"user": frappe.session.user}, "warehouse")
        if warehouse:
            pricing._set(doc, "reserve_warehouse", warehouse)


@on_copy(DOCTYPE)
def on_copy_customer_order(doc, source):
    for row in pricing._get(doc, "inventory", []):
        pricing._set(row, "reserve", 0)


# ---------------------------------------------------------------- T-2755: «Послуги»

# the item type of each table of the order of sale
GOODS_ITEM_TYPES = ("stock",)
SERVICE_ITEM_TYPES = ("service",)
TABLE_ITEM_TYPES = {pricing.TABLE: GOODS_ITEM_TYPES, pricing.SERVICES: SERVICE_ITEM_TYPES}

# «Послуги» run the same «При зміні» as «Товари» (no reserve: the column is not in the table)
for _field, _handler in (
    ("item", on_change_item),
    ("item_variant", on_change_item_variant),
    ("qty", on_change_qty),
    ("uom", on_change_uom),
    ("price", on_change_price),
    ("discount_percent", on_change_discount_percent),
    ("vat_rate", on_change_vat_rate),
    ("amount", on_change_amount),
    ("discount_amount", on_change_discount_amount),
    ("vat_amount", on_change_vat_amount),
):
    on_change(DOCTYPE, f"{pricing.SERVICES}.{_field}")(_handler)


def table_for_item(item) -> str:
    """The table of the order of sale for the item: «Послуги» for a service, «Товари» for the rest."""
    item_type = frappe.db.get_value("Item", item, "item_type") if item else None
    return pricing.SERVICES if item_type in SERVICE_ITEM_TYPES else pricing.TABLE


@choice(DOCTYPE, "inventory.item", message="Номенклатура „{значення}“ не є товаром: послуги вносяться на вкладці „Послуги“")
def goods_item_choice(doc, row=None):
    return {"item_type": ["in", list(GOODS_ITEM_TYPES)]}


@choice(DOCTYPE, "inventory.uom")
@choice(DOCTYPE, "services.uom")
def uom_choice(doc, row=None):
    return pricing.uom_filters(row)


@choice(DOCTYPE, "services.item", message="Номенклатура „{значення}“ не є послугою: товари вносяться на вкладці „Товари“")
def service_item_choice(doc, row=None):
    return {"item_type": ["in", list(SERVICE_ITEM_TYPES)]}
