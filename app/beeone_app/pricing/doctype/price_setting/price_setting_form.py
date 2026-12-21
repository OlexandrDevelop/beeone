# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Price Setting: field behavior of the document «Встановлення цін» (CIN-013).

Source: docs/ціноутворення/встановлення-цін.md (Поведінка полів; Алгоритми А1-А4).
The current price (old_price) is read by А1 in price_setting.py; here the form handlers keep it, the unit, the
currency and the new price consistent. The new price is never replaced by the current one except where the docs say so.
"""

import json
from decimal import Decimal

import frappe

from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.pricing.doctype.price_setting.price_setting import (
    TABLES,
    _d,
    _get,
    _round2,
    calc_new_price,
    moment,
    refresh_old_price,
    register_slice,
    unit_factor,
)

DOCTYPE = "Price Setting"
TABLE_TITLES = {"prices": "Ціни", "counterparty_prices": "Ціни контрагента"}
CURRENCY_CHANGED = "Валюта виду цін змінилась: перевірте ціну"


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _active_rows(doc):
    table = TABLES.get(_get(doc, "operation_kind"))
    return list(doc.get(table) or []) if table else []


def _row_table(doc, row):
    for table in TABLES.values():
        if row in (doc.get(table) or []):
            return table
    return None


def _price(value):
    return float(_round2(_d(value)))


def _variant_belongs(item, variant) -> bool:
    owner, category = frappe.db.get_value("Item Variant", variant, ["item", "item_category"]) or (None, None)
    return owner == item or (bool(category) and category == frappe.db.get_value("Item", item, "category"))


def _supplier_sku(doc, row):
    """The supplier SKU of the last register record of the key, if there is one."""
    found = frappe.get_all(
        "Counterparty Item Price",
        filters={
            "counterparty_price_type": _get(doc, "counterparty_price_type"),
            "item": _get(row, "item"),
            "item_variant": _get(row, "item_variant") or ["is", "not set"],
        },
        fields=["supplier_sku"],
        order_by="period desc, creation desc",
        limit=1,
    )
    return found[0].supplier_sku if found else None


# ---------------------------------------------------------------- header


@on_create(DOCTYPE)
def on_create_price_setting(doc):
    now = frappe.utils.now_datetime()
    doc.operation_kind = doc.operation_kind or "own_prices"
    doc.posting_date = now.date()
    doc.posting_time = now.strftime("%H:%M:%S")


@on_copy(DOCTYPE)
def on_copy_price_setting(doc, source):
    """А4: the rows keep price, old_price is read at the moment of the copy; number and basis are cleared."""
    now = frappe.utils.now_datetime()
    doc.basis_document = None
    doc.posting_date = now.date()
    doc.posting_time = now.strftime("%H:%M:%S")
    for row in _active_rows(doc):
        refresh_old_price(doc, row)


def _refresh_all(doc):
    for row in _active_rows(doc):
        refresh_old_price(doc, row)


def _on_moment_change(doc):
    _refresh_all(doc)
    if not _get(doc, "posting_date"):
        return
    at = moment(doc.posting_date, _get(doc, "posting_time"))
    if at > frappe.utils.now_datetime():
        frappe.msgprint(f"Ціни почнуть діяти з {at}", indicator="blue")


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _on_moment_change(doc)


@on_change(DOCTYPE, "posting_time")
def on_change_posting_time(doc, row=None):
    _on_moment_change(doc)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    """The table of the other kind is hidden: its rows are cleared after the confirmation."""
    kind = _get(doc, "operation_kind")
    for kind_name, table in TABLES.items():
        if kind_name != kind and (doc.get(table) or []):
            confirm(f"Табличну частину «{TABLE_TITLES[table]}» буде очищено. Продовжити?", key="clear_hidden_table")
            doc.set(table, [])
    if kind != "counterparty_prices":
        doc.counterparty = None
        doc.counterparty_price_type = None
    doc.rows_count = len(_active_rows(doc))


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    price_type = _get(doc, "counterparty_price_type")
    if price_type and frappe.db.get_value("Counterparty Price Type", price_type, "counterparty") != doc.counterparty:
        doc.counterparty_price_type = None
    if not _get(doc, "counterparty_price_type") and doc.counterparty:
        doc.counterparty_price_type = frappe.db.get_value(
            "Counterparty Price Type", {"counterparty": doc.counterparty, "is_default": 1}, "name"
        )
    _refresh_all(doc)


@on_change(DOCTYPE, "counterparty_price_type")
def on_change_counterparty_price_type(doc, row=None):
    _refresh_all(doc)


# ---------------------------------------------------------------- rows (both tables)


def _on_item_change(doc, row):
    if row is None:
        return
    item = _get(row, "item")
    if _get(row, "item_variant") and (not item or not _variant_belongs(item, _get(row, "item_variant"))):
        _set(row, "item_variant", None)
    if item:
        from beeone_app.products.platform import get_document_uom
        doc_uom = get_document_uom(item)
        _set(row, "uom", doc_uom["uom"])
        _set(row, "conversion_factor", doc_uom["conversion_factor"])
    else:
        _set(row, "uom", None)
        _set(row, "conversion_factor", 1)
    refresh_old_price(doc, row)
    _set(row, "price", _get(row, "old_price") or 0)
    if _row_table(doc, row) == "counterparty_prices":
        _set(row, "supplier_sku", _supplier_sku(doc, row) if item else None)


def _on_variant_change(doc, row):
    if row is None:
        return
    before = _get(row, "old_price")
    refresh_old_price(doc, row)
    # the price typed by the user stays; one equal to the previous current price follows the new one
    if _get(row, "price") is None or _d(_get(row, "price")) == _d(before):
        _set(row, "price", _get(row, "old_price") or 0)


def _on_uom_change(doc, row):
    if row is None:
        return
    old_k = _d(_get(row, "conversion_factor", 1)) or Decimal(1)
    new_k = unit_factor(_get(row, "item"), _get(row, "uom"))
    _set(row, "conversion_factor", float(new_k))
    refresh_old_price(doc, row)
    _set(row, "price", float(_round2(_d(_get(row, "price")) / old_k * new_k)) if _get(row, "price") else 0)


def _on_price_change(doc, row):
    if row is not None:
        _set(row, "price", _price(_get(row, "price")))


@on_change(DOCTYPE, "prices.price_type")
def on_change_price_type(doc, row=None):
    if row is None:
        return
    before = _get(row, "currency")
    refresh_old_price(doc, row)
    if before and _get(row, "currency") != before and _d(_get(row, "price")):
        frappe.msgprint(CURRENCY_CHANGED, indicator="orange")


@on_change(DOCTYPE, "prices.item")
def on_change_item(doc, row=None):
    _on_item_change(doc, row)


@on_change(DOCTYPE, "prices.item_variant")
def on_change_variant(doc, row=None):
    _on_variant_change(doc, row)


@on_change(DOCTYPE, "prices.uom")
def on_change_uom(doc, row=None):
    _on_uom_change(doc, row)


@on_change(DOCTYPE, "prices.price")
def on_change_price(doc, row=None):
    _on_price_change(doc, row)


@on_change(DOCTYPE, "counterparty_prices.item")
def on_change_cp_item(doc, row=None):
    _on_item_change(doc, row)


@on_change(DOCTYPE, "counterparty_prices.item_variant")
def on_change_cp_variant(doc, row=None):
    _on_variant_change(doc, row)


@on_change(DOCTYPE, "counterparty_prices.uom")
def on_change_cp_uom(doc, row=None):
    _on_uom_change(doc, row)


@on_change(DOCTYPE, "counterparty_prices.price")
def on_change_cp_price(doc, row=None):
    _on_price_change(doc, row)


@on_change(DOCTYPE, "prices.old_price")
@on_change(DOCTYPE, "prices.currency")
@on_change(DOCTYPE, "counterparty_prices.old_price")
def on_change_readonly(doc, row=None):
    """Calculated columns: a typed value is put back."""
    if row is not None:
        refresh_old_price(doc, row)


@totals(DOCTYPE)
def calc_totals(doc):
    for table in TABLES.values():
        for index, line in enumerate(doc.get(table) or [], start=1):
            line.idx = index
    doc.rows_count = len(_active_rows(doc))


# ---------------------------------------------------------------- А2


@frappe.whitelist()
def calculate_prices(
    doc,
    method,
    percent=0,
    amount=0,
    source_price_type=None,
    source_counterparty_price_type=None,
    rounding_method=None,
    round_up=0,
    rows=None,
):
    """А2: «Розрахувати ціни» for the selected rows (all by default) of the active table.

    Returns {"prices": {idx: price}, "missing": [idx, ...]}: a row without a source price is not changed
    and is marked, a price is never invented. Methods: from_price_type, by_percent, by_amount,
    from_counterparty_price (the formula is `calc_new_price`, the one of «Формування цін»).
    """
    if isinstance(doc, str):
        doc = json.loads(doc)
    if isinstance(rows, str):
        rows = json.loads(rows)
    if _get(doc, "operation_kind") != "own_prices":
        frappe.throw("Розрахунок цін доступний для виду операції «Ціни номенклатури»")
    at = moment(_get(doc, "posting_date") or frappe.utils.today(), _get(doc, "posting_time"))
    prices, missing = {}, []
    for index, row in enumerate(_get(doc, "prices") or [], start=1):
        number = _get(row, "idx", index)
        if rows and number not in rows:
            continue
        base = _base_price(doc, row, method, at, source_price_type, source_counterparty_price_type)
        if base is None:
            missing.append(number)
            continue
        target = frappe.db.get_value("Price Type", row.get("price_type"), ["rounding_method", "round_up"], as_dict=True)
        prices[number] = calc_new_price(
            method,
            base,
            percent,
            amount,
            rounding_method or (target and target.rounding_method),
            bool(int(round_up or 0)) if rounding_method else bool(target and target.round_up),
        )
    return {"prices": prices, "missing": missing}


def _base_price(doc, row, method, at, source_price_type, source_counterparty_price_type):
    """The price the formula starts from, in the unit of the row; None when there is no source."""
    factor = _d(_get(row, "conversion_factor", 1)) or Decimal(1)
    if method in ("by_percent", "by_amount"):
        return _get(row, "old_price") if _get(row, "old_price") else None
    if method == "from_price_type":
        kind, source = "own_prices", source_price_type
        source_doctype = "Price Type"
    elif method == "from_counterparty_price":
        kind, source = "counterparty_prices", source_counterparty_price_type
        source_doctype = "Counterparty Price Type"
    else:
        return None
    if not source:
        return None
    found = register_slice(kind, source, row.get("item"), _get(row, "item_variant"), at)
    if not found:
        return None
    price, k_reg = found
    price = price / k_reg * factor
    # step 3: currency by the rate on the date, the VAT attribute by the VAT rate of the item
    source_currency, source_vat = frappe.db.get_value(source_doctype, source, ["currency", "amount_includes_vat"])
    target_currency, target_vat = frappe.db.get_value(
        "Price Type", row.get("price_type"), ["currency", "amount_includes_vat"]
    )
    if source_currency and target_currency and source_currency != target_currency:
        from beeone_app.sales.doctype.customer_order.pricing import _currency_rate

        source_rate, source_mult = _currency_rate(source_currency, at.date())
        target_rate, target_mult = _currency_rate(target_currency, at.date())
        price = price * (source_rate / source_mult) / (target_rate / target_mult)
    if bool(source_vat) != bool(target_vat):
        vat = _d(frappe.db.get_value("VAT Rate", frappe.db.get_value("Item", row.get("item"), "vat_rate"), "rate"))
        factor_vat = 1 + vat / 100
        price = price / factor_vat if source_vat else price * factor_vat
    return float(price)
