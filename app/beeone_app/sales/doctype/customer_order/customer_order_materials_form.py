# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order, kind «Замовлення-наряд»: «При зміні» of the columns of the «Матеріали» table (PRD-029).

Source of truth: docs/продажі/замовлення-покупця.md («Поведінка колонок ТЧ „Матеріали“»). The price is A1, the amounts
are A2 without the discount columns (`pricing.py`); the materials of the customer (`source_kind = customer`) cost nothing
and have no reserve. The checks are in `customer_order_materials_checks.py`.
"""

import frappe

from beeone_app.company.settings import is_enabled
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change
from beeone_app.inventory import stock_queries
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_lines_form import (
    NO_PRICE_RIGHT,
    _exempt_vat_rate,
    _variant_fits_item,
)
from beeone_app.sales.doctype.customer_order.customer_order_works_form import CUSTOMER_MATERIAL
from beeone_app.sales.platform import SALES_PRICE_EDITOR_ROLE

DOCTYPE = "Customer Order"
TABLE = "materials"
OWN_MATERIAL = "own"
# the columns that are unavailable in a row of the materials of the customer
CUSTOMER_LOCKED_COLUMNS = ("price", "amount", "vat_amount", "total", "reserve")


def is_customer_material(row) -> bool:
    return pricing._get(row, "source_kind") == CUSTOMER_MATERIAL


def locked_columns(row) -> tuple:
    """Metadata of the row: the columns that are read-only now."""
    return CUSTOMER_LOCKED_COLUMNS if is_customer_material(row) else ()


def _zero_amounts(row):
    for column in CUSTOMER_LOCKED_COLUMNS:
        pricing._set(row, column, 0)


def recalc_material(doc, row):
    """A2 without the discount: `amount = round(qty × price, 2)`, then VAT and total; zero for the materials of the customer."""
    if is_customer_material(row):
        return _zero_amounts(row)
    pricing._set(row, "amount", float(pricing._amount_without_discount(row)))
    pricing._count_vat(doc, row)


def _cap_reserve(row):
    qty = pricing._dec(pricing._get(row, "qty"))
    if pricing._dec(pricing._get(row, "reserve")) > qty:
        pricing._set(row, "reserve", float(qty))


def _refill_price(doc, row):
    price, warning = pricing.price_for_row(doc, row)
    if warning:
        frappe.msgprint(warning, indicator="orange")
    pricing._set(row, "price", price)


def _set_default_warehouse(doc, row):
    if pricing._dec(pricing._get(row, "reserve")) > 0 and not pricing._get(doc, "reserve_warehouse"):
        warehouse = frappe.db.get_value("User Default", {"user": frappe.session.user}, "warehouse")
        if warehouse:
            pricing._set(doc, "reserve_warehouse", warehouse)


# ---------------------------------------------------------------- columns


@on_change(DOCTYPE, "materials.item")
def on_change_material_item(doc, row=None):
    if row is None:
        return
    item = pricing._get(row, "item")
    if not item:
        return
    values = frappe.db.get_value("Item", item, ["stock_uom", "vat_rate"], as_dict=True)
    if not values:
        return
    pricing._set(row, "source_kind", OWN_MATERIAL)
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
    vat_rate = values.vat_rate
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        vat_rate = _exempt_vat_rate() or vat_rate
    pricing._set(row, "vat_rate", vat_rate)
    _refill_price(doc, row)
    recalc_material(doc, row)
    _cap_reserve(row)
    if is_enabled("auto_reserve") and not is_customer_material(row):
        pricing._set(row, "reserve", pricing._get(row, "qty"))
        _set_default_warehouse(doc, row)


@on_change(DOCTYPE, "materials.item_variant")
def on_change_material_variant(doc, row=None):
    if row is None:
        return
    # `Item Batch` has no variant of its own: the batch fits the row while its owner is the item of the row
    batch = pricing._get(row, "batch")
    if batch and frappe.db.get_value("Item Batch", batch, "item") != pricing._get(row, "item"):
        pricing._set(row, "batch", None)
    if pricing._get(doc, "price_type") and not is_customer_material(row):
        _refill_price(doc, row)
    recalc_material(doc, row)


@on_change(DOCTYPE, "materials.qty")
def on_change_material_qty(doc, row=None):
    if row is None:
        return
    recalc_material(doc, row)
    _cap_reserve(row)


@on_change(DOCTYPE, "materials.uom")
def on_change_material_uom(doc, row=None):
    if row is None:
        return
    old_factor = pricing._dec(pricing._get(row, "conversion_factor", 1)) or pricing.Decimal(1)
    factor = pricing.Decimal(1)
    if pricing._get(row, "uom_doctype") == "Item UOM" and pricing._get(row, "uom"):
        factor = pricing._dec(frappe.db.get_value("Item UOM", pricing._get(row, "uom"), "conversion_factor")) or factor
    pricing._set(row, "conversion_factor", float(factor))
    if pricing._get(doc, "price_type"):
        _refill_price(doc, row)
    else:
        pricing._set(row, "price", float(pricing._round2(pricing._dec(pricing._get(row, "price")) * factor / old_factor)))
    pricing._set(row, "reserve", float(pricing._dec(pricing._get(row, "reserve")) * old_factor / factor))
    recalc_material(doc, row)
    _cap_reserve(row)


@on_change(DOCTYPE, "materials.price")
def on_change_material_price(doc, row=None):
    if row is None:
        return
    if SALES_PRICE_EDITOR_ROLE not in frappe.get_roles():
        frappe.throw(NO_PRICE_RIGHT, exc=frappe.PermissionError)
    recalc_material(doc, row)


@on_change(DOCTYPE, "materials.amount")
def on_change_material_amount(doc, row=None):
    """Manual `amount`: the price follows it (`price = round(amount / qty, 2)`)."""
    if row is None:
        return
    if is_customer_material(row):
        return _zero_amounts(row)
    qty = pricing._dec(pricing._get(row, "qty"))
    if qty:
        pricing._set(row, "price", float(pricing._round2(pricing._dec(pricing._get(row, "amount")) / qty)))
    pricing._count_vat(doc, row)


@on_change(DOCTYPE, "materials.vat_rate")
def on_change_material_vat_rate(doc, row=None):
    if row is not None:
        recalc_material(doc, row)


@on_change(DOCTYPE, "materials.reserve")
def on_change_material_reserve(doc, row=None):
    """The sums stay; a reserve above zero without the reserve warehouse takes the main warehouse of the user."""
    if row is None:
        return
    if is_customer_material(row):
        return pricing._set(row, "reserve", 0)
    _set_default_warehouse(doc, row)


@on_change(DOCTYPE, "materials.source_kind")
def on_change_material_source_kind(doc, row=None):
    if row is None:
        return
    if is_customer_material(row):
        return _zero_amounts(row)
    if pricing._get(row, "item"):
        _refill_price(doc, row)
    recalc_material(doc, row)


# ---------------------------------------------------------------- «Заповнити резерв»


def fill_reserve(doc):
    """«Заповнити резерв» for the materials: `reserve = min(qty, free balance)` of the own rows; the rows of the customer stay."""
    warehouse = pricing._get(doc, "reserve_warehouse")
    if not warehouse:
        return
    for row in pricing._get(doc, TABLE, []):
        if is_customer_material(row) or not pricing._get(row, "item"):
            continue
        free = stock_queries.free_balance(
            pricing._get(doc, "organization"),
            warehouse,
            row.item,
            pricing._get(row, "item_variant") or "",
            pricing._get(row, "batch") or "",
        )[0]
        factor = pricing._dec(pricing._get(row, "conversion_factor", 1)) or pricing.Decimal(1)
        reserve = min(pricing._dec(pricing._get(row, "qty")), max(pricing._dec(free), pricing.Decimal(0)) / factor)
        pricing._set(row, "reserve", float(reserve))


def fill_inventory_reserve(doc):
    """«Заповнити резерв» of the table «Запаси» (замовлення-покупця.md: reserve = min(qty, free balance on the
    reserve warehouse)), the stock items only; T-2549."""
    warehouse = pricing._get(doc, "reserve_warehouse")
    if not warehouse:
        frappe.throw("Вкажіть склад резерву")
    for row in pricing._get(doc, "inventory", []):
        item = pricing._get(row, "item")
        if not item or frappe.db.get_value("Item", item, "item_type") != "stock":
            continue
        free = stock_queries.free_balance(
            pricing._get(doc, "organization"),
            warehouse,
            item,
            pricing._get(row, "item_variant") or "",
            pricing._get(row, "batch") or "",
        )[0]
        factor = pricing._dec(pricing._get(row, "conversion_factor", 1)) or pricing.Decimal(1)
        reserve = min(pricing._dec(pricing._get(row, "qty")), max(pricing._dec(free), pricing.Decimal(0)) / factor)
        pricing._set(row, "reserve", float(reserve))


@frappe.whitelist()
def fill_reserve_command(doc):
    """The command «Заповнити резерв» of the form: the reserve of «Запаси» and of the materials; the document back."""
    import json

    doc = frappe.get_doc(json.loads(doc) if isinstance(doc, str) else doc)
    doc.check_permission("write" if not doc.is_new() else "create")
    if not is_enabled("use_reservation"):
        frappe.throw("Резервування запасів вимкнено в налаштуваннях")
    fill_inventory_reserve(doc)
    fill_reserve(doc)
    return doc.as_dict()


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "materials.item")
def material_item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": "stock"}


@choice(DOCTYPE, "materials.item_variant")
def material_item_variant_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    if not item:
        return {"disabled": 0}
    category = frappe.db.get_value("Item", item, "category")
    names = frappe.get_all("Item Variant", filters={"item": item}, pluck="name")
    if category:
        names += frappe.get_all("Item Variant", filters={"item_category": category, "item": ["is", "not set"]}, pluck="name")
    return {"disabled": 0, "name": ["in", names or [""]]}


@choice(DOCTYPE, "materials.batch")
def material_batch_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    return {"item": item} if item else {}


@choice(DOCTYPE, "materials.uom")
def material_uom_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    return {"item": item} if item else {}


@choice(DOCTYPE, "materials.vat_rate", message="Для документа без ПДВ доступна лише ставка „Без ПДВ“")
def material_vat_rate_choice(doc, row=None):
    return {"vat_kind": "exempt"} if pricing._get(doc, "vat_taxation") == "not_taxable" else {}
