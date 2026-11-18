# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: «При зміні», choices and visibility of the columns of «Запаси» (PRD-042).

Source of truth: docs/продажі/рахунок-на-оплату.md (section «Поведінка полів › ТЧ «Запаси»»). The rows behave
as in the Customer Order (PRD-023/024) without `batch` and `reserve`; the arithmetic is `customer_order.pricing`.
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import on_change, on_copy, totals
from hivefirm.sales.doctype.customer_order import pricing
from hivefirm.sales.doctype.customer_order.customer_order_prices_form import current_discount_percent
from hivefirm.sales.platform import SALES_PRICE_EDITOR_ROLE

DOCTYPE = "Sales Invoice for Payment"
NO_PRICE_RIGHT = "Немає права змінювати ціни в документах продажу"
INVOICE_ITEM_TYPES = ("stock", "service", "work", "bundle")


def _setting(fieldname):
    """A constant of HiveFirm Settings; None when the setting does not exist."""
    from hivefirm.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _exempt_vat_rate():
    return frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")


def _variant_fits_item(variant, item):
    """The owner of the variant is the item or the category of the item."""
    values = frappe.db.get_value("Item Variant", variant, ["item", "item_category"], as_dict=True)
    if not values:
        return False
    if values.item:
        return values.item == item
    category = frappe.db.get_value("Item", item, "category")
    return bool(values.item_category) and values.item_category == category


def _price_by_type(doc, row):
    """Price of the row by A1; a warning of the function is shown."""
    price, warning = pricing.price_for_row(doc, row)
    if warning:
        frappe.msgprint(warning, indicator="orange")
    return price


# ---------------------------------------------------------------- item, variant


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
    variant = pricing._get(row, "item_variant")
    if variant and not _variant_fits_item(variant, item):
        pricing._set(row, "item_variant", None)
    pricing._set(row, "uom_doctype", "UOM")
    pricing._set(row, "uom", values.stock_uom)
    pricing._set(row, "conversion_factor", 1)
    if not pricing._dec(pricing._get(row, "qty")):
        pricing._set(row, "qty", 1)
    vat_rate = values.vat_rate
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        vat_rate = _exempt_vat_rate() or vat_rate
    pricing._set(row, "vat_rate", vat_rate)
    pricing._set(row, "discount_percent", float(current_discount_percent(doc)))
    pricing._set(row, "price", _price_by_type(doc, row))
    pricing._set(row, "content", None)
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    if row is None:
        return
    if pricing._get(doc, "price_type"):
        pricing._set(row, "price", _price_by_type(doc, row))
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)


# ---------------------------------------------------------------- qty, uom


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is None:
        return
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is None:
        return
    old_factor = pricing._dec(pricing._get(row, "conversion_factor", 1)) or pricing.Decimal(1)
    factor = pricing.Decimal(1)
    if pricing._get(row, "uom_doctype") == "Item UOM" and pricing._get(row, "uom"):
        factor = pricing._dec(frappe.db.get_value("Item UOM", pricing._get(row, "uom"), "conversion_factor")) or factor
    pricing._set(row, "conversion_factor", float(factor))
    price = pricing._round2(pricing._dec(pricing._get(row, "price")) / old_factor * factor)
    pricing._set(row, "price", float(price))
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)


@choice(DOCTYPE, "inventory.uom")
def uom_choice(doc, row=None):
    """The base unit of the item or the units owned by it; nothing before the item is chosen."""
    item = pricing._get(row, "item") if row is not None else None
    if not item:
        return {"name": ["in", [""]]}
    return {"item": item}


# ---------------------------------------------------------------- price, discount, amount, VAT


@on_change(DOCTYPE, "inventory.price")
def on_change_price(doc, row=None):
    if row is None:
        return
    if SALES_PRICE_EDITOR_ROLE not in frappe.get_roles():
        frappe.throw(NO_PRICE_RIGHT, exc=frappe.PermissionError)
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.discount_percent")
def on_change_discount_percent(doc, row=None):
    if row is None:
        return
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.discount_amount")
def on_change_discount_amount(doc, row=None):
    if row is None:
        return
    pricing.recalc_from_discount_amount(row, doc)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.amount")
def on_change_amount(doc, row=None):
    if row is None:
        return
    pricing.recalc_from_amount(row, doc)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.vat_rate")
def on_change_vat_rate(doc, row=None):
    if row is None:
        return
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.vat_amount")
def on_change_vat_amount(doc, row=None):
    """A manual VAT sum changes only `total`; `total` itself is not edited."""
    if row is None:
        return
    pricing.recalc_from_vat_amount(row, doc)
    pricing.recalc_totals(doc)


@choice(DOCTYPE, "inventory.vat_rate", message="Для документа без ПДВ доступна лише ставка „Без ПДВ“")
def vat_rate_choice(doc, row=None):
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        return {"vat_kind": "exempt"}
    return {}


# ---------------------------------------------------------------- choices of item and variant


@choice(DOCTYPE, "inventory.item", message="Номенклатура „{значення}“ не може бути в рахунку")
def item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", list(INVOICE_ITEM_TYPES)]}


@choice(DOCTYPE, "inventory.item_variant")
def item_variant_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    if not item:
        return {"disabled": 0}
    category = frappe.db.get_value("Item", item, "category")
    names = frappe.get_all("Item Variant", filters={"item": item}, pluck="name")
    if category:
        names += frappe.get_all(
            "Item Variant", filters={"item_category": category, "item": ["is", "not set"]}, pluck="name"
        )
    return {"disabled": 0, "name": ["in", names or [""]]}


# ---------------------------------------------------------------- idx, totals, visibility


@on_copy(DOCTYPE)
def on_copy_items(doc, source):
    pricing.renumber(doc)


@totals(DOCTYPE)
def calc_invoice_totals(doc):
    """Rows are renumbered after add/delete/move; the totals follow the rows."""
    pricing.renumber(doc)
    pricing.recalc_totals(doc)


def hidden_fields(doc):
    """Columns hidden by the functional options: `uom` without several units (the main one is used),
    `item_variant` without variants, the VAT columns for a document not taxed with VAT."""
    hidden = set()
    if not _setting("use_multiple_uom"):
        hidden.add("inventory.uom")
    if not _setting("use_item_variants"):
        hidden.add("inventory.item_variant")
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        hidden.update(("inventory.vat_rate", "inventory.vat_amount", "inventory.total"))
    return hidden


def read_only_fields(doc):
    """`idx` and `total` are read-only."""
    return {"inventory.idx", "inventory.total"}
