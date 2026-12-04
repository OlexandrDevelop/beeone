# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Thin layer between the retail subsystem and the pricing subsystem (ROZ-072).

Source of truth: docs/ціноутворення/ціни-номенклатури.md (slice of the latest), docs/роздріб/чек.md, А2.
"""

from decimal import Decimal

import frappe
from frappe.utils import get_datetime, getdate

PRICE_REGISTER = "Item Price"


def _day_end(date):
    return get_datetime(f"{getdate(date).isoformat()} 23:59:59.999999") if date else None


def _latest_records(price_type, item, variant, moment):
    """Latest record of every UOM for (price_type, item, variant) at the moment."""
    filters = {"price_type": price_type, "item": item, "item_variant": variant or ["is", "not set"]}
    if moment:
        filters["period"] = ["<=", moment]
    rows = frappe.get_all(
        PRICE_REGISTER,
        filters=filters,
        fields=["price", "uom", "conversion_factor"],
        order_by="period desc, creation desc",
    )
    latest = {}
    for row in rows:
        latest.setdefault(row.uom, row)
    return list(latest.values())


def _factor_of(item, uom):
    stock_uom = frappe.db.get_value("Item", item, "stock_uom")
    if not uom or uom == stock_uom:
        return Decimal(1)
    factor = frappe.db.get_value("Item UOM", {"item": item, "uom": uom}, "conversion_factor")
    return Decimal(str(factor or 1))


def get_price(price_type, item, variant, uom, date):
    """Price with VAT of the item in the UOM from the price type on the date; None when there is no price.

    The record of the UOM is used as is; without it the price of the base UOM is multiplied by the factor of the UOM.
    A record of the exact variant is preferred to one without a variant.
    """
    if not price_type or not item:
        return None
    moment = _day_end(date)
    stock_uom = frappe.db.get_value("Item", item, "stock_uom")
    for key in ((variant, None) if variant else (None,)):
        records = _latest_records(price_type, item, key, moment)
        if not records:
            continue
        for record in records:
            if record.uom == uom:
                return Decimal(str(record.price))
        base = next((r for r in records if r.uom == stock_uom or Decimal(str(r.conversion_factor or 1)) == 1), None)
        if base:
            return Decimal(str(base.price)) * _factor_of(item, uom)
        record = records[0]
        per_base = Decimal(str(record.price)) / Decimal(str(record.conversion_factor or 1))
        return per_base * _factor_of(item, uom)
    return None


# ---------------------------------------------------------------- discounts (ROZ-074)


def card_percent(card, date=None):
    """Current percent of the discount card (`current_percent`); 0 without a card."""
    if not card:
        return Decimal(0)
    return Decimal(str(frappe.db.get_value("Discount Card", card, "current_percent") or 0))


def get_auto_discounts(doc):
    """{row number (1-based): (percent, automatic discount name)} — the best automatic discount of every row.

    Uses the engine of the automatic discounts (CIN-016): the highest percent wins, an equal one goes to the lower
    code. Empty when the discounts or the automatic discounts are off.
    """
    from beeone_app.pricing import discount_engine as engine

    if not engine._enabled():
        return {}
    day = getdate(engine._get(doc, "posting_date") or frappe.utils.today())
    moment = engine._document_moment(doc)
    lines = engine._lines(doc)
    rate = engine._rate(doc)
    document_amount = sum((line.amount for line in lines), Decimal(0)) * rate
    best = {}
    for discount in engine._active_discounts():
        for number, percent in engine._percents_of(discount, doc, lines, day, moment, document_amount, rate).items():
            if number not in best or percent > best[number][0]:
                best[number] = (percent, discount.name)
    return best
