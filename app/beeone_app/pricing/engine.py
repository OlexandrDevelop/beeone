# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Prices of a dynamic price type counted as the user's 1С does (2026-11-24, ДопОбщийМодуль.ПолучитьПроцентНаценки of
the configuration «ТТВ», «ВключитьНовоеЦенообразование»):

    price = base × (1 + markup / 100), rounded by the price type

- base: the last purchase price of the item (the supplier prices «Counterparty Item Price» the purchase receipt
  registers, of any supplier, the latest on the date, per base unit) — `base_source` = «last_purchase»; or the price of
  another price type (`base_price_type`);
- markup: the row of the item in «Націнки за групами номенклатури» of the price type, else of its group, then of the
  group above… (as the 1С register «ПроцентНаценкиПоПапкамНоменклатуры»); none — the markup of the price type.

`prices()` counts many items with a few queries (the picker shows hundreds of rows at once).
"""

from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

import frappe

STEPS = {
    "step_0_01": Decimal("0.01"), "step_0_05": Decimal("0.05"), "step_0_10": Decimal("0.1"),
    "step_0_50": Decimal("0.5"), "step_1": Decimal(1), "step_5": Decimal(5), "step_10": Decimal(10),
    "step_50": Decimal(50), "step_100": Decimal(100),
}
TYPE_FIELDS = ["name", "is_dynamic", "base_source", "base_price_type", "markup_percent", "rounding_method", "round_up",
               "amount_includes_vat"]


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _cache(name):
    """A dict of this request (frappe.local is reset for every request and every console session)."""
    found = getattr(frappe.local, name, None)
    if found is None:
        found = {}
        setattr(frappe.local, name, found)
    return found


def settings(price_type):
    cache = _cache("hf_price_types")
    if price_type not in cache:
        cache[price_type] = frappe.db.get_value("Price Type", price_type, TYPE_FIELDS, as_dict=True)
    return cache[price_type]


def _markups(price_type):
    """{item or group: markup} of the price type."""
    cache = _cache("hf_price_markups")
    if price_type not in cache:
        cache[price_type] = {r.item: _dec(r.markup_percent) for r in frappe.get_all(
            "Price Type Group Markup", filters={"parent": price_type, "parenttype": "Price Type"},
            fields=["item", "markup_percent"])}
    return cache[price_type]


def _parents(items):
    """{item: parent group} of the items and of all their groups up to the root."""
    cache = _cache("hf_item_parents")
    todo = {i for i in items if i and i not in cache}
    while todo:
        rows = frappe.get_all("Item", filters={"name": ["in", list(todo)]}, fields=["name", "parent_item"])
        for r in rows:
            cache[r.name] = r.parent_item
        found = {r.name for r in rows}
        for name in todo - found:
            cache[name] = None
        todo = {r.parent_item for r in rows if r.parent_item and r.parent_item not in cache}
    return cache


def markup(price_type, item, own=None):
    """The markup of the item: its row, else the nearest group up the tree, else the markup of the price type."""
    table = _markups(price_type)
    if table:
        parents = _parents([item])
        node, seen = item, set()
        while node and node not in seen:
            if node in table:
                return table[node]
            seen.add(node)
            node = parents.get(node)
            if node and node not in parents:
                parents = _parents([node])
    return _dec(own if own is not None else (settings(price_type) or {}).get("markup_percent"))


def last_purchase(items, date, item_variant=None):
    """{item: (price per base unit, price includes VAT)} — the latest supplier price of each item on the date."""
    items = [i for i in items if i]
    if not items:
        return {}
    variant = "and coalesce(p.item_variant, '') in (%(variant)s, '')" if item_variant else ""
    rows = frappe.db.sql(
        f"""select p.item, p.price, p.conversion_factor, coalesce(t.amount_includes_vat, 1) as includes_vat
            from `tabCounterparty Item Price` p
            left join `tabCounterparty Price Type` t on t.name = p.counterparty_price_type
            where p.item in %(items)s and p.period <= %(until)s {variant}
            order by p.item, p.period desc, p.creation desc""",
        {"items": tuple(items), "until": f"{date} 23:59:59.999999", "variant": item_variant or ""},
        as_dict=True,
    )
    out = {}
    for r in rows:
        if r.item not in out:
            out[r.item] = (_dec(r.price) / (_dec(r.conversion_factor) or Decimal(1)), bool(r.includes_vat))
    return out


def round_price(price, type_settings):
    step = STEPS.get(type_settings.rounding_method or "step_0_01", Decimal("0.01"))
    rounding = ROUND_CEILING if type_settings.round_up else ROUND_HALF_UP
    return (price / step).quantize(Decimal(1), rounding=rounding) * step


def with_vat(base, base_includes_vat, type_includes_vat, vat_rate):
    """The base brought to the VAT flag of the price type."""
    if vat_rate and bool(base_includes_vat) != bool(type_includes_vat):
        factor = 1 + _dec(vat_rate) / 100
        return base / factor if base_includes_vat else base * factor
    return base


def prices(price_type, items, date, vat_rates=None):
    """{item: price per base unit} of a last-purchase price type for many items (the items without a purchase are
    absent); `vat_rates` {item: rate %} brings a base of another VAT flag to the price type."""
    s = settings(price_type)
    if not s or not s.is_dynamic or s.base_source != "last_purchase":
        return {}
    vat_rates = vat_rates or {}
    out = {}
    for item, (base, base_vat) in last_purchase(items, date).items():
        base = with_vat(base, base_vat, s.amount_includes_vat, vat_rates.get(item))
        out[item] = round_price(base * (1 + markup(price_type, item, s.markup_percent) / 100), s)
    return out
