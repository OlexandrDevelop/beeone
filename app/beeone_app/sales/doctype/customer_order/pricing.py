# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: price of a row (A1), amounts of a row (A2), refill of prices (A3), totals (PRD-023).

Source of truth: docs/продажі/замовлення-покупця.md (sections «Підсумки документа», «Алгоритми» А1–А3).
Money is counted in Decimal and rounded to 2 places half-up only where the docs say so.
"""

import importlib
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

import frappe

TABLE = "inventory"
# the order of sale keeps the goods in «Товари» (`inventory`) and the services in «Послуги» (`services`), both of
# the row DocType Customer Order Inventory; the totals, prices and discounts count both (T-2755)
SERVICES = "services"
SALE_TABLES = (TABLE, SERVICES)
CENT = Decimal("0.01")
ROUNDING_STEPS = {
    "step_0_01": Decimal("0.01"),
    "step_0_05": Decimal("0.05"),
    "step_0_10": Decimal("0.1"),
    "step_0_50": Decimal("0.5"),
    "step_1": Decimal(1),
    "step_5": Decimal(5),
    "step_10": Decimal(10),
    "step_50": Decimal(50),
    "step_100": Decimal(100),
}


def _get(obj, field, default=None):
    value = obj.get(field) if hasattr(obj, "get") else getattr(obj, field, None)
    return default if value is None else value


def _set(obj, field, value):
    if hasattr(obj, "set") and callable(obj.set):
        obj.set(field, value)
    elif isinstance(obj, dict):
        obj[field] = value
    else:
        setattr(obj, field, value)


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _round2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _vat_rate(row) -> Decimal:
    vat_rate = _get(row, "vat_rate")
    if not vat_rate:
        return Decimal(0)
    return _dec(frappe.db.get_value("VAT Rate", vat_rate, "rate"))


# ---------------------------------------------------------------- A1


def _slice_last(price_type, item, item_variant, date):
    """The last record of the register on the date: (price per its unit, k) or None."""
    filters = {
        "price_type": price_type,
        "item": item,
        "item_variant": item_variant or ["is", "not set"],
        "period": ["<=", f"{date} 23:59:59.999999"],
    }
    found = frappe.get_all(
        "Item Price",
        filters=filters,
        fields=["price", "conversion_factor"],
        order_by="period desc, creation desc",
        limit=1,
    )
    if not found:
        return None
    return _dec(found[0].price), (_dec(found[0].conversion_factor) or Decimal(1))


def _register_price(price_type, item, item_variant, date, depth=0, vat_rate=None):
    """Price per base unit of the price type (None when not set); dynamic types are counted from the base one."""
    from beeone_app.pricing import engine

    settings = engine.settings(price_type)
    if settings and settings.is_dynamic and settings.base_source == "last_purchase":
        # 1С «ТТВ»: the last purchase price of the item × (1 + the markup of its group)
        found = engine.last_purchase([item], date, item_variant).get(item)
        if not found:
            return None
        base = engine.with_vat(found[0], found[1], settings.amount_includes_vat, vat_rate)
        return engine.round_price(base * (1 + engine.markup(price_type, item, settings.markup_percent) / 100), settings)
    if settings and settings.is_dynamic and settings.base_price_type and depth < 10:
        base = _register_price(settings.base_price_type, item, item_variant, date, depth + 1, vat_rate)
        if base is None:
            return None
        # B2.3: the base price goes to the VAT flag of the dynamic price type
        base_includes_vat = bool(frappe.db.get_value("Price Type", settings.base_price_type, "amount_includes_vat"))
        if vat_rate and base_includes_vat != bool(settings.amount_includes_vat):
            factor = 1 + _dec(vat_rate) / 100
            base = base / factor if base_includes_vat else base * factor
        price = base * (1 + engine.markup(price_type, item, settings.markup_percent) / 100)
        step = ROUNDING_STEPS.get(settings.rounding_method or "step_0_01", CENT)
        rounding = ROUND_CEILING if settings.round_up else ROUND_HALF_UP
        return (price / step).quantize(Decimal(1), rounding=rounding) * step
    for variant in ((item_variant, None) if item_variant else (None,)):
        found = _slice_last(price_type, item, variant, date)
        if found:
            price, k_price = found
            return price / k_price
    return None


def _currency_rate(currency, date):
    """(rate, multiplicity) of the currency on the date; the accounting currency is always 1/1."""
    from beeone_app.company.settings import get_setting

    if not currency or currency == get_setting("accounting_currency"):
        return Decimal(1), Decimal(1)
    found = frappe.db.get_value(
        "Currency Rate",
        {"currency": currency, "rate_date": ["<=", date]},
        ["rate", "multiplicity"],
        order_by="rate_date desc",
    )
    if not found:
        return Decimal(1), Decimal(1)
    return _dec(found[0]) or Decimal(1), _dec(found[1]) or Decimal(1)


def price_for_row(doc, row):
    """A1: (price of the row in the unit and currency of the row, warning or None)."""
    price_type = _get(doc, "price_type")
    if not price_type:
        return 0.0, None
    item = _get(row, "item")
    date = str(_get(doc, "posting_date") or frappe.utils.today())[:10]
    price = _register_price(price_type, item, _get(row, "item_variant"), date, vat_rate=_vat_rate(row))
    if price is None:
        title = frappe.db.get_value("Price Type", price_type, "title") or price_type
        name = frappe.db.get_value("Item", item, "item_name") or item
        return 0.0, f"Не встановлено ціну виду «{title}» для «{name}»"

    price *= _dec(_get(row, "conversion_factor", 1)) or Decimal(1)

    type_currency, type_includes_vat = frappe.db.get_value(
        "Price Type", price_type, ["currency", "amount_includes_vat"]
    )
    currency = _get(doc, "currency")
    if currency and type_currency and type_currency != currency:
        type_rate, type_multiplicity = _currency_rate(type_currency, date)
        rate = _dec(_get(doc, "exchange_rate", 1)) or Decimal(1)
        multiplicity = _dec(_get(doc, "exchange_multiplicity", 1)) or Decimal(1)
        price = price * (type_rate / type_multiplicity) / (rate / multiplicity)

    if _get(doc, "vat_taxation", "taxable") == "taxable" and bool(type_includes_vat) != bool(
        _get(doc, "amount_includes_vat", 0)
    ):
        factor = 1 + _vat_rate(row) / 100
        price = price / factor if type_includes_vat else price * factor
    return float(_round2(price)), None


# ---------------------------------------------------------------- A2


def _count_vat(doc, row):
    """Step 4: VAT and total of the row from `amount`."""
    amount = _dec(_get(row, "amount"))
    rate = _vat_rate(row)
    if _get(doc, "amount_includes_vat", 0):
        vat_amount = _round2(amount * rate / (100 + rate))
        total = amount
    else:
        vat_amount = _round2(amount * rate / 100)
        total = amount + vat_amount
    _set(row, "vat_amount", float(vat_amount))
    _set(row, "total", float(total))


def _amount_without_discount(row) -> Decimal:
    return _round2(_dec(_get(row, "qty")) * _dec(_get(row, "price")))


def recalc_row(doc, row):
    """A2 steps 1–4."""
    without_discount = _amount_without_discount(row)
    discount_amount = _round2(without_discount * _dec(_get(row, "discount_percent")) / 100)
    _set(row, "discount_amount", float(discount_amount))
    _set(row, "amount", float(without_discount - discount_amount))
    _count_vat(doc, row)


def recalc_from_amount(row, doc=None):
    """Manual `amount`: the price and the percent follow it; the entered amount and discount are kept."""
    qty = _dec(_get(row, "qty"))
    amount = _dec(_get(row, "amount"))
    discount_amount = _dec(_get(row, "discount_amount"))
    if qty:
        _set(row, "price", float(_round2((amount + discount_amount) / qty)))
    without_discount = amount + discount_amount
    if without_discount:
        _set(row, "discount_percent", float(_round2(discount_amount / without_discount * 100)))
    _count_vat(doc if doc is not None else {}, row)


def recalc_from_discount_amount(row, doc=None):
    """Manual `discount_amount`: the percent follows it, then A2 steps 3–4."""
    without_discount = _amount_without_discount(row)
    discount_amount = _dec(_get(row, "discount_amount"))
    if without_discount:
        _set(row, "discount_percent", float(_round2(discount_amount / without_discount * 100)))
    _set(row, "amount", float(without_discount - discount_amount))
    _count_vat(doc if doc is not None else {}, row)


def recalc_from_vat_amount(row, doc=None):
    """Manual `vat_amount`: only `total` changes (and only when the amount does not include VAT)."""
    if not _get(doc if doc is not None else {}, "amount_includes_vat", 0):
        _set(row, "total", float(_dec(_get(row, "amount")) + _dec(_get(row, "vat_amount"))))


# ---------------------------------------------------------------- A3, totals


def refill_prices(doc):
    """A3: A1 then A2 for every row (a manual price too), then the totals."""
    warnings = []
    for row in sale_rows(doc):
        price, warning = price_for_row(doc, row)
        _set(row, "price", price)
        recalc_row(doc, row)
        if warning:
            warnings.append(warning)
    recalc_totals(doc)
    return warnings


def renumber(doc, table=TABLE):
    for idx, row in enumerate(_get(doc, table, []), start=1):
        _set(row, "idx", idx)


def sale_rows(doc) -> list:
    """The rows of «Товари» then «Послуги» (a document without `services` gives its `inventory`)."""
    return [row for table in SALE_TABLES for row in _get(doc, table, []) or []]


def recalc_totals(doc, tables=SALE_TABLES):
    """`document_amount`, `vat_amount`, `discount_amount` of the document from the rows of the tables."""
    if _get(doc, "operation_kind") == "work_order" and tables in ((TABLE,), SALE_TABLES):
        return
    rows = [row for table in tables for row in _get(doc, table, [])]
    _set(doc, "document_amount", float(sum((_dec(_get(row, "total")) for row in rows), Decimal(0))))
    _set(doc, "vat_amount", float(sum((_dec(_get(row, "vat_amount")) for row in rows), Decimal(0))))
    _set(doc, "discount_amount", float(sum((_dec(_get(row, "discount_amount")) for row in rows), Decimal(0))))
    try:
        calendar = importlib.import_module("beeone_app.sales.doctype.customer_order.customer_order_calendar_form")
    except ImportError:
        return
    recalc_calendar = getattr(calendar, "recalc_calendar", None)
    if recalc_calendar:
        recalc_calendar(doc)


def uom_filters(row):
    """Filter of the choice of the unit of a row: the base unit of the item and the units of its packagings.

    The column `uom` is a dynamic link: a «UOM» row takes the base unit and the units the item has a packaging in
    (such a unit is turned into the packaging by `resolve_packaging`); an «Item UOM» row takes the packagings of the item.
    """
    item = _get(row, "item") if row is not None else None
    if not item:
        return {"name": ["in", [""]]}
    if _get(row, "uom_doctype") == "Item UOM":
        return {"item": item, "disabled": 0}
    names = {frappe.db.get_value("Item", item, "stock_uom")}
    names.update(frappe.get_all("Item UOM", filters={"item": item, "disabled": 0}, pluck="uom"))
    return {"name": ["in", sorted(n for n in names if n) or [""]]}


def resolve_packaging(row):
    """A unit chosen from the list of the base units that the item has as packaging becomes that packaging."""
    item, uom = _get(row, "item"), _get(row, "uom")
    if not item or not uom or _get(row, "uom_doctype") == "Item UOM":
        return
    if uom == frappe.db.get_value("Item", item, "stock_uom"):
        return
    packaging = frappe.db.get_value("Item UOM", {"item": item, "uom": uom, "disabled": 0}, "name")
    if packaging:
        _set(row, "uom_doctype", "Item UOM")
        _set(row, "uom", packaging)
