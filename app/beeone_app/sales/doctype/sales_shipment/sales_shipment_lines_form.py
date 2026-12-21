# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Shipment: «При зміні» and choices of the calculating columns of the «Запаси» table — quantity, unit, price,
discount, amount, VAT, order of the row, applied discounts (PRD-063).

Source of truth: docs/продажі/видаткова-накладна.md (section «Поведінка полів › ТЧ «Запаси»», algorithms А1–А3).
The arithmetic is the one of the customer order (`customer_order/pricing.py`, PRD-023); the totals are counted by
`calc_sales_shipment_totals` (PRD-061); the server checks are in `sales_shipment_lines_checks.py`.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy
from beeone_app.products.platform import fill_places
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_shipment.sales_shipment_header2_form import _exempt_vat_rate
from beeone_app.sales.platform import SALES_PRICE_EDITOR_ROLE

DOCTYPE = "Sales Shipment"
NO_PRICE_RIGHT = "Немає права змінювати ціни в документах продажу"
DISCOUNT_RANGE = "Знижка має бути від −100 до 100"
DETAIL = "auto_discount_detail"
ORDER_CANCELED_GROUP = "canceled"


def _apply_auto_discounts(doc):
    """Re-apply the automatic discounts (PRD-025); the engine does nothing while the options are off."""
    from beeone_app.pricing.discount_engine import apply_automatic_discounts

    apply_automatic_discounts(doc)


def _check_percent(row):
    if abs(pricing._dec(pricing._get(row, "discount_percent"))) > 100:
        frappe.throw(DISCOUNT_RANGE)


# ---------------------------------------------------------------- qty, uom


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is None:
        return
    pricing.recalc_row(doc, row)
    fill_places(row)
    _apply_auto_discounts(doc)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is None:
        return
    pricing.resolve_packaging(row)
    old_factor = pricing._dec(pricing._get(row, "conversion_factor", 1)) or pricing.Decimal(1)
    factor = pricing.Decimal(1)
    if pricing._get(row, "uom_doctype") == "Item UOM" and pricing._get(row, "uom"):
        factor = pricing._dec(frappe.db.get_value("Item UOM", pricing._get(row, "uom"), "conversion_factor")) or factor
    pricing._set(row, "conversion_factor", float(factor))
    if pricing._get(doc, "price_type") and not pricing._get(row, "row_order"):
        price, warning = pricing.price_for_row(doc, row)
        if warning:
            frappe.msgprint(warning, indicator="orange")
    else:  # a price of the order (or without a price type) follows the factor proportionally
        price = float(pricing._round2(pricing._dec(pricing._get(row, "price")) * factor / old_factor))
    pricing._set(row, "price", price)
    pricing.recalc_row(doc, row)
    fill_places(row)
    _apply_auto_discounts(doc)


@on_change(DOCTYPE, "inventory.places_uom")
def on_change_places_uom(doc, row=None):
    if row is not None:
        fill_places(row)


@choice(DOCTYPE, "inventory.uom")
def uom_choice(doc, row=None):
    return pricing.uom_filters(row)


# ---------------------------------------------------------------- price, discount, amount


@on_change(DOCTYPE, "inventory.price")
def on_change_price(doc, row=None):
    if row is None:
        return
    if SALES_PRICE_EDITOR_ROLE not in frappe.get_roles():
        frappe.throw(NO_PRICE_RIGHT, exc=frappe.PermissionError)
    if pricing._dec(pricing._get(row, "price")) < 0:
        frappe.throw("Ціна не може бути від'ємною")
    pricing.recalc_row(doc, row)
    _apply_auto_discounts(doc)


@on_change(DOCTYPE, "inventory.discount_percent")
def on_change_discount_percent(doc, row=None):
    if row is None:
        return
    _check_percent(row)
    pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.discount_amount")
def on_change_discount_amount(doc, row=None):
    """A manual fixed discount by sum: the percent follows it; automatic discounts do not overwrite a bigger one."""
    if row is not None:
        pricing.recalc_from_discount_amount(row, doc)


@on_change(DOCTYPE, "inventory.amount")
def on_change_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_amount(row, doc)


# ---------------------------------------------------------------- VAT


@on_change(DOCTYPE, "inventory.vat_rate")
def on_change_vat_rate(doc, row=None):
    if row is None:
        return
    if pricing._get(doc, "vat_taxation") == "not_taxable" and pricing._get(row, "vat_rate") != _exempt_vat_rate():
        pricing._set(row, "vat_rate", _exempt_vat_rate())
    pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.vat_amount")
def on_change_vat_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_vat_amount(row, doc)


@choice(DOCTYPE, "inventory.vat_rate")
def vat_rate_choice(doc, row=None):
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        return {"vat_kind": "exempt"}
    return {}


# ---------------------------------------------------------------- order of the row, content


@choice(DOCTYPE, "inventory.row_order")
def row_order_choice(doc, row=None):
    """Orders of this counterparty and organization, not canceled, that contain the item of the row."""
    filters = {
        "counterparty": pricing._get(doc, "counterparty") or "",
        "organization": pricing._get(doc, "organization") or "",
    }
    canceled = frappe.get_all("Customer Order State", filters={"state_group": ORDER_CANCELED_GROUP}, pluck="name")
    if canceled:
        filters["order_state"] = ["not in", canceled]
    item = pricing._get(row, "item") if row is not None else None
    if item:
        with_item = frappe.get_all(
            "Customer Order Inventory", filters={"item": item, "parenttype": "Customer Order"}, pluck="parent"
        )
        filters["name"] = ["in", with_item or [""]]
    return filters


@on_change(DOCTYPE, "inventory.row_order")
def on_change_row_order(doc, row=None):
    """The source of the write-off changes (reserve of the order, A7); nothing is recounted here."""


@on_change(DOCTYPE, "inventory.content")
def on_change_content(doc, row=None):
    """The content only replaces the name in print; nothing is recounted."""


# ---------------------------------------------------------------- copy


@on_copy(DOCTYPE)
def on_copy_lines(doc, source):
    """The applied discounts are recounted, not copied; `content` and `row_order` stay."""
    if isinstance(doc, dict):
        doc[DETAIL] = []
    else:
        doc.set(DETAIL, [])
    _apply_auto_discounts(doc)
