# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order, kind «Замовлення-наряд»: extra header fields, the «Роботи і послуги» table and the totals (PRD-028).

Source of truth: docs/продажі/замовлення-покупця.md («Замовлення-наряд › Додаткові поля шапки», «Підсумки замовлення-наряду»,
«Поведінка додаткових полів шапки», «Поведінка колонок ТЧ „Роботи і послуги“»). The rows are counted by the same
algorithms A1/A2 as «Запаси» (`pricing.py`); the checks are in `customer_order_works_checks.py`.
"""

from datetime import timedelta

import frappe
from frappe.utils import get_datetime, nowtime

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create, totals
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_prices_form import current_discount_percent
from beeone_app.sales.doctype.customer_order.customer_order_lines_form import (
    NO_PRICE_RIGHT,
    _exempt_vat_rate,
    _variant_fits_item,
)
from beeone_app.sales.platform import SALES_PRICE_EDITOR_ROLE

DOCTYPE = "Customer Order"
TABLE = "works"
WORK_ITEM_TYPES = ["work", "service"]
ONE_HOUR = timedelta(hours=1)
# `materials.source_kind` of the materials of the customer: they cost nothing and stay out of the totals
CUSTOMER_MATERIAL = "customer"


def _is_work_order(doc) -> bool:
    return pricing._get(doc, "operation_kind") == "work_order"


def _rows(doc, table=TABLE):
    return list(pricing._get(doc, table, []) or [])


# ---------------------------------------------------------------- work interval: creation and copy


def _next_hour(value):
    """The next whole hour after `value`: 10:20 → 11:00."""
    value = get_datetime(value)
    return value.replace(minute=0, second=0, microsecond=0) + ONE_HOUR


def _document_moment(doc):
    date = pricing._get(doc, "posting_date") or frappe.utils.today()
    return get_datetime(f"{str(date)[:10]} {pricing._get(doc, 'posting_time') or nowtime()}")


def fill_work_interval(doc, duration=ONE_HOUR):
    """`work_start` = the document date rounded up to the next hour; `work_end` = `work_start` + `duration`."""
    start = _next_hour(_document_moment(doc))
    pricing._set(doc, "work_start", start)
    pricing._set(doc, "work_end", start + duration)


def fill_interval_from_basis(doc, basis):
    """On the basis of an order: `work_start` = `shipment_date` of the basis, `work_end` = `work_start` + 1 hour."""
    shipment = pricing._get(basis, "shipment_date")
    if not shipment:
        return fill_work_interval(doc)
    start = get_datetime(f"{str(shipment)[:10]} 00:00:00")
    pricing._set(doc, "work_start", start)
    pricing._set(doc, "work_end", start + ONE_HOUR)


@on_create(DOCTYPE)
def on_create_work_order(doc):
    if _is_work_order(doc) and not pricing._get(doc, "work_start"):
        fill_work_interval(doc)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    """The kind was switched to «Замовлення-наряд» after the creation: the interval is filled the same way."""
    if _is_work_order(doc) and not pricing._get(doc, "work_start"):
        fill_work_interval(doc)


@on_copy(DOCTYPE)
def on_copy_work_order(doc, source):
    """The copy starts at the new document date and keeps the duration of the original."""
    if not _is_work_order(doc):
        return
    start, end = pricing._get(source, "work_start"), pricing._get(source, "work_end")
    duration = get_datetime(end) - get_datetime(start) if start and end else ONE_HOUR
    fill_work_interval(doc, max(duration, timedelta(0)))
    pricing._set(doc, "work_object", pricing._get(source, "work_object"))
    pricing._set(doc, "default_performer", pricing._get(source, "default_performer"))


# ---------------------------------------------------------------- work interval: on change


def _previous_work_start(doc):
    """The previous `work_start`: the value passed by the caller, else the saved one."""
    hint = pricing._get(doc, "_previous_work_start")
    if hint:
        return hint
    name = pricing._get(doc, "name")
    if name and frappe.db.exists(DOCTYPE, name):
        return frappe.db.get_value(DOCTYPE, name, "work_start")
    return None


def warn_performers_outside(doc):
    """The rows of «Виконавці» outside the interval are only marked with a warning, never changed."""
    start, end = pricing._get(doc, "work_start"), pricing._get(doc, "work_end")
    if not start or not end:
        return
    start, end = get_datetime(start), get_datetime(end)
    for no, row in enumerate(_rows(doc, "performers"), start=1):
        line_start, line_end = pricing._get(row, "line_start"), pricing._get(row, "line_end")
        if (line_start and get_datetime(line_start) < start) or (line_end and get_datetime(line_end) > end):
            frappe.msgprint(f"Інтервал виконавця в рядку {no} виходить за інтервал робіт", indicator="orange")


@on_change(DOCTYPE, "work_start")
def on_change_work_start(doc, row=None):
    new_start = pricing._get(doc, "work_start")
    old_start = _previous_work_start(doc)
    end = pricing._get(doc, "work_end")
    if new_start and old_start and end:
        old_start, new_start, end = get_datetime(old_start), get_datetime(new_start), get_datetime(end)
        if end >= old_start:
            pricing._set(doc, "work_end", end + (new_start - old_start))
    if new_start:
        pricing._set(doc, "_previous_work_start", new_start)
    warn_performers_outside(doc)


@on_change(DOCTYPE, "work_end")
def on_change_work_end(doc, row=None):
    """The end does not move anything; only the performers outside the new interval are marked."""
    warn_performers_outside(doc)


@on_change(DOCTYPE, "default_performer")
def on_change_default_performer(doc, row=None):
    """The performer goes into the new rows of «Виконавці» (those without an employee); the filled rows stay."""
    performer = pricing._get(doc, "default_performer")
    if not performer:
        return
    for performer_row in _rows(doc, "performers"):
        if not pricing._get(performer_row, "employee"):
            pricing._set(performer_row, "employee", performer)


@choice(DOCTYPE, "default_performer")
def default_performer_choice(doc, row=None):
    filters = {"state": ["!=", "dismissed"], "deletion_mark": 0}
    if doc.get("organization"):
        filters["organization"] = doc.get("organization")
    return filters


# ---------------------------------------------------------------- «Роботи і послуги»: columns


def _standard_hours(item):
    return pricing._dec(frappe.db.get_value("Item", item, "standard_duration_hours")) if item else pricing.Decimal(0)


def _set_duration(row):
    """`duration_hours` = the standard duration of the item × `qty` (only when the item has a standard)."""
    standard = _standard_hours(pricing._get(row, "item"))
    if standard:
        pricing._set(row, "duration_hours", float(pricing._round2(standard * pricing._dec(pricing._get(row, "qty")))))


def _refill_price(doc, row):
    price, warning = pricing.price_for_row(doc, row)
    if warning:
        frappe.msgprint(warning, indicator="orange")
    pricing._set(row, "price", price)


@on_change(DOCTYPE, "works.item")
def on_change_work_item(doc, row=None):
    if row is None:
        return
    item = pricing._get(row, "item")
    if not item:
        return
    values = frappe.db.get_value("Item", item, ["stock_uom", "vat_rate", "standard_duration_hours"], as_dict=True)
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
    pricing._set(row, "content", None)
    vat_rate = values.vat_rate
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        vat_rate = _exempt_vat_rate() or vat_rate
    pricing._set(row, "vat_rate", vat_rate)
    pricing._set(row, "discount_percent", float(current_discount_percent(doc)))
    _refill_price(doc, row)
    pricing._set(
        row, "duration_hours", float(pricing._round2(pricing._dec(values.standard_duration_hours) * pricing._dec(row.qty)))
    )
    pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "works.item_variant")
def on_change_work_item_variant(doc, row=None):
    if row is None:
        return
    if pricing._get(doc, "price_type"):
        _refill_price(doc, row)
    pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "works.qty")
def on_change_work_qty(doc, row=None):
    if row is None:
        return
    pricing.recalc_row(doc, row)
    _set_duration(row)


@on_change(DOCTYPE, "works.uom")
def on_change_work_uom(doc, row=None):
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
    pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "works.price")
def on_change_work_price(doc, row=None):
    if row is None:
        return
    if SALES_PRICE_EDITOR_ROLE not in frappe.get_roles():
        frappe.throw(NO_PRICE_RIGHT, exc=frappe.PermissionError)
    pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "works.discount_percent")
def on_change_work_discount_percent(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "works.vat_rate")
def on_change_work_vat_rate(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "works.amount")
def on_change_work_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_amount(row, doc)


@on_change(DOCTYPE, "works.discount_amount")
def on_change_work_discount_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_discount_amount(row, doc)


@on_change(DOCTYPE, "works.vat_amount")
def on_change_work_vat_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_vat_amount(row, doc)


# ---------------------------------------------------------------- «Роботи і послуги»: choices


@choice(DOCTYPE, "works.item")
def work_item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", WORK_ITEM_TYPES]}


@choice(DOCTYPE, "works.item_variant")
def work_item_variant_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    if not item:
        return {"disabled": 0}
    category = frappe.db.get_value("Item", item, "category")
    names = frappe.get_all("Item Variant", filters={"item": item}, pluck="name")
    if category:
        names += frappe.get_all("Item Variant", filters={"item_category": category, "item": ["is", "not set"]}, pluck="name")
    return {"disabled": 0, "name": ["in", names or [""]]}


@choice(DOCTYPE, "works.uom")
def work_uom_choice(doc, row=None):
    item = pricing._get(row, "item") if row is not None else None
    return {"item": item} if item else {}


@choice(DOCTYPE, "works.vat_rate", message="Для документа без ПДВ доступна лише ставка „Без ПДВ“")
def work_vat_rate_choice(doc, row=None):
    return {"vat_kind": "exempt"} if pricing._get(doc, "vat_taxation") == "not_taxable" else {}


# ---------------------------------------------------------------- totals


def recalc_work_order_totals(doc):
    """`document_amount` = Σ works.total + Σ own materials.total; `vat_amount` likewise; `discount_amount` = Σ works.discount_amount."""
    works = _rows(doc)
    materials = [row for row in _rows(doc, "materials") if pricing._get(row, "source_kind") != CUSTOMER_MATERIAL]
    zero = pricing.Decimal(0)
    pricing._set(doc, "document_amount", float(sum((pricing._dec(pricing._get(r, "total")) for r in works + materials), zero)))
    pricing._set(doc, "vat_amount", float(sum((pricing._dec(pricing._get(r, "vat_amount")) for r in works + materials), zero)))
    pricing._set(doc, "discount_amount", float(sum((pricing._dec(pricing._get(r, "discount_amount")) for r in works), zero)))
    from beeone_app.sales.doctype.customer_order.customer_order_calendar_form import recalc_calendar

    recalc_calendar(doc)


@totals(DOCTYPE)
def calc_work_order_totals(doc):
    if not _is_work_order(doc):
        return
    for table in (TABLE, "materials", "performers"):
        pricing.renumber(doc, table)
    recalc_work_order_totals(doc)
