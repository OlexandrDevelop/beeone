# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Service Act: «При зміні», choices and visibility of the columns of the «Послуги» table (PRD-092).

Source of truth: docs/продажі/акт-виконаних-робіт.md (section «Поведінка полів › ТЧ «Послуги»»).
The arithmetic is `pricing.py` (PRD-023); the server checks are in service_act_rows_checks.py.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, totals
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_prices_form import _type_percent
from beeone_app.sales.platform import SALES_PRICE_EDITOR_ROLE

DOCTYPE = "Service Act"
TABLE = "services"
SERVICE_TYPES = ("service", "work")
NO_PRICE_RIGHT = "Немає права змінювати ціни в документах продажу"


def _exempt_vat_rate():
    return frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")


def variant_fits_item(variant, item):
    """The owner of the variant is the item or the category of the item."""
    values = frappe.db.get_value("Item Variant", variant, ["item", "item_category"], as_dict=True)
    if not values:
        return False
    if values.item:
        return values.item == item
    category = frappe.db.get_value("Item", item, "category")
    return bool(values.item_category) and values.item_category == category


def _reprice(doc, row):
    """A1 for the row; the price stays when the document has no price type."""
    if not pricing._get(doc, "price_type"):
        return
    price, warning = pricing.price_for_row(doc, row)
    if warning:
        frappe.msgprint(warning, indicator="orange")
    pricing._set(row, "price", price)


# ---------------------------------------------------------------- idx, totals


@totals(DOCTYPE)
def calc_service_act_totals(doc):
    pricing.renumber(doc, TABLE)
    pricing.recalc_totals(doc, (TABLE,))


# ---------------------------------------------------------------- item, variant


@on_change(DOCTYPE, "services.item")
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
    if variant and not variant_fits_item(variant, item):
        pricing._set(row, "item_variant", None)
    from beeone_app.products.platform import get_document_uom
    doc_uom = get_document_uom(item)
    pricing._set(row, "uom_doctype", doc_uom["uom_doctype"])
    pricing._set(row, "uom", doc_uom["uom"])
    pricing._set(row, "conversion_factor", doc_uom["conversion_factor"])
    if not pricing._dec(pricing._get(row, "qty")):
        pricing._set(row, "qty", 1)
    vat_rate = values.vat_rate
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        vat_rate = _exempt_vat_rate() or vat_rate
    pricing._set(row, "vat_rate", vat_rate)
    pricing._set(row, "discount_percent", float(_type_percent(doc)))
    pricing._set(row, "content", None)
    if not pricing._get(row, "row_order") and pricing._get(doc, "customer_order"):
        pricing._set(row, "row_order", pricing._get(doc, "customer_order"))
    _reprice(doc, row)
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc, (TABLE,))


@on_change(DOCTYPE, "services.item_variant")
def on_change_item_variant(doc, row=None):
    if row is None:
        return
    _reprice(doc, row)
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc, (TABLE,))


# ---------------------------------------------------------------- qty, uom


@on_change(DOCTYPE, "services.qty")
def on_change_qty(doc, row=None):
    if row is None:
        return
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc, (TABLE,))


@on_change(DOCTYPE, "services.uom")
def on_change_uom(doc, row=None):
    if row is None:
        return
    old_factor = pricing._dec(pricing._get(row, "conversion_factor", 1)) or pricing.Decimal(1)
    factor = pricing.Decimal(1)
    if pricing._get(row, "uom_doctype") == "Item UOM" and pricing._get(row, "uom"):
        factor = pricing._dec(frappe.db.get_value("Item UOM", row.uom, "conversion_factor")) or factor
    pricing._set(row, "conversion_factor", float(factor))
    price = pricing._round2(pricing._dec(pricing._get(row, "price")) * factor / old_factor)
    pricing._set(row, "price", float(price))
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc, (TABLE,))


# ---------------------------------------------------------------- price, discount, amount, VAT


@on_change(DOCTYPE, "services.price")
def on_change_price(doc, row=None):
    if row is None:
        return
    if SALES_PRICE_EDITOR_ROLE not in frappe.get_roles():
        frappe.throw(NO_PRICE_RIGHT, exc=frappe.PermissionError)
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc, (TABLE,))


@on_change(DOCTYPE, "services.discount_percent")
def on_change_discount_percent(doc, row=None):
    if row is None:
        return
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc, (TABLE,))


@on_change(DOCTYPE, "services.discount_amount")
def on_change_discount_amount(doc, row=None):
    if row is None:
        return
    pricing.recalc_from_discount_amount(row, doc)
    pricing.recalc_totals(doc, (TABLE,))


@on_change(DOCTYPE, "services.amount")
def on_change_amount(doc, row=None):
    if row is None:
        return
    pricing.recalc_from_amount(row, doc)
    pricing.recalc_totals(doc, (TABLE,))


@on_change(DOCTYPE, "services.vat_rate")
def on_change_vat_rate(doc, row=None):
    if row is None:
        return
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc, (TABLE,))


@on_change(DOCTYPE, "services.vat_amount")
def on_change_vat_amount(doc, row=None):
    if row is None:
        return
    pricing.recalc_from_vat_amount(row, doc)
    pricing.recalc_totals(doc, (TABLE,))


@on_change(DOCTYPE, "row_order")
def on_change_row_order(doc, row=None):
    """Changes only the data of the row; the movement of «Замовлення покупців» is PRD-094."""


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "services.item")
def item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", list(SERVICE_TYPES)]}


@choice(DOCTYPE, "services.item_variant")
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


@choice(DOCTYPE, "services.uom")
def uom_choice(doc, row=None):
    return pricing.uom_filters(row)


def orders_with_item(item, counterparty, organization):
    """Orders of the counterparty and the organization that contain the item in a row of a service or a work."""
    if not item or frappe.db.get_value("Item", item, "item_type") not in SERVICE_TYPES:
        return []
    names = set()
    for child in ("Customer Order Inventory", "Customer Order Work"):
        names.update(frappe.get_all(child, filters={"item": item}, pluck="parent", limit_page_length=0))
    if not names:
        return []
    return frappe.get_all(
        "Customer Order",
        filters={
            "name": ["in", list(names)],
            "counterparty": counterparty or "",
            "organization": organization or "",
            "deletion_mark": 0,
        },
        pluck="name",
    )


@choice(DOCTYPE, "services.row_order", message="Замовлення „{значення}“ не підходить для цього рядка")
def row_order_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    filters = {
        "counterparty": pricing._get(doc, "counterparty") or "",
        "organization": pricing._get(doc, "organization") or "",
        "deletion_mark": 0,
    }
    if item:
        filters["name"] = [
            "in",
            orders_with_item(item, filters["counterparty"], filters["organization"]) or [""],
        ]
    return filters


# ---------------------------------------------------------------- visibility


def column_state(doc, column):
    """Availability of a column of «Послуги»: {"read_only": bool, "hidden": bool}."""
    from beeone_app.company.settings import is_enabled

    read_only = hidden = False
    if column == "idx":
        read_only = True
    elif column == "item_variant":
        hidden = not is_enabled("use_item_variants")
    elif column in ("uom", "conversion_factor"):
        hidden = not is_enabled("use_multiple_uom")
    elif column in ("vat_rate", "vat_amount", "total"):
        hidden = pricing._get(doc, "vat_taxation") == "not_taxable"
    elif column == "price":
        read_only = SALES_PRICE_EDITOR_ROLE not in frappe.get_roles()
    return {"read_only": read_only, "hidden": hidden}
