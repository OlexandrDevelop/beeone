# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: «При зміні», choices and visibility of the columns of «Товари» and «Послуги» (PRD-042, T-2760).

Source of truth: docs/продажі/рахунок-на-оплату.md (section «Поведінка полів › ТЧ «Товари»», «ТЧ «Послуги»»). The rows
behave as in the Customer Order (PRD-023/024) without `batch` and `reserve`; the arithmetic is `customer_order.pricing`.
«Послуги» (`services`) are rows of the same DocType as «Товари» (`inventory`) and run the same handlers; «Товари» take
the goods (Запас, Набір), «Послуги» the services and works, as in 1С (СчетНаОплатуПокупателю «Товары» / «Услуги»).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, totals
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_prices_form import current_discount_percent
from beeone_app.sales.platform import SALES_PRICE_EDITOR_ROLE

DOCTYPE = "Sales Invoice for Payment"
NO_PRICE_RIGHT = "Немає права змінювати ціни в документах продажу"
INVOICE_ITEM_TYPES = ("stock", "service", "work", "bundle")
# T-2760: the item types of each table of the invoice
GOODS, SERVICES = pricing.TABLE, pricing.SERVICES
TABLES = (GOODS, SERVICES)
GOODS_ITEM_TYPES = ("stock", "bundle")
SERVICE_ITEM_TYPES = ("service", "work")
TABLE_ITEM_TYPES = {GOODS: GOODS_ITEM_TYPES, SERVICES: SERVICE_ITEM_TYPES}


def table_for_item(item) -> str:
    """The table of the invoice for the item: «Послуги» for a service or a work, «Товари» for the rest."""
    item_type = frappe.db.get_value("Item", item, "item_type") if item else None
    return SERVICES if item_type in SERVICE_ITEM_TYPES else GOODS


def invoice_rows(doc) -> list:
    """The rows of «Товари», then «Послуги»."""
    return [row for table in TABLES for row in pricing._get(doc, table, []) or []]


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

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
    return pricing.uom_filters(row)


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


choice(DOCTYPE, "services.vat_rate", message="Для документа без ПДВ доступна лише ставка „Без ПДВ“")(vat_rate_choice)


# ---------------------------------------------------------------- choices of item and variant


@choice(DOCTYPE, "inventory.item", message="Номенклатура „{значення}“ не є товаром: послуги вносяться на вкладці „Послуги“")
def item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", list(GOODS_ITEM_TYPES)]}


@choice(DOCTYPE, "services.item", message="Номенклатура „{значення}“ не є послугою: товари вносяться на вкладці „Товари“")
def service_item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", list(SERVICE_ITEM_TYPES)]}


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
    for table in TABLES:
        pricing.renumber(doc, table)


@totals(DOCTYPE)
def calc_invoice_totals(doc):
    """Rows are renumbered after add/delete/move; the totals follow the rows of both tables."""
    for table in TABLES:
        pricing.renumber(doc, table)
    pricing.recalc_totals(doc, TABLES)


def hidden_fields(doc):
    """Columns hidden by the functional options: `uom` without several units (the main one is used),
    `item_variant` without variants, the VAT columns for a document not taxed with VAT."""
    hidden = set()
    columns = []
    if not _setting("use_multiple_uom"):
        columns.append("uom")
    if not _setting("use_item_variants"):
        columns.append("item_variant")
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        columns.extend(("vat_rate", "vat_amount", "total"))
    hidden.update(f"{table}.{column}" for table in TABLES for column in columns)
    return hidden


def read_only_fields(doc):
    """`idx` and `total` are read-only."""
    return {f"{table}.{column}" for table in TABLES for column in ("idx", "total")}


# ---------------------------------------------------------------- T-2760: «Послуги» run the same handlers as «Товари»

for _field, _handler in (
    ("item", on_change_item),
    ("item_variant", on_change_item_variant),
    ("qty", on_change_qty),
    ("uom", on_change_uom),
    ("price", on_change_price),
    ("discount_percent", on_change_discount_percent),
    ("discount_amount", on_change_discount_amount),
    ("amount", on_change_amount),
    ("vat_rate", on_change_vat_rate),
    ("vat_amount", on_change_vat_amount),
):
    on_change(DOCTYPE, f"{SERVICES}.{_field}")(_handler)
choice(DOCTYPE, f"{SERVICES}.uom")(uom_choice)
choice(DOCTYPE, f"{SERVICES}.item_variant")(item_variant_choice)
