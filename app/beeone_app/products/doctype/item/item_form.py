# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Returnable packaging flag and deposit price of Item (NOM-022).

Source of truth: docs/номенклатура/номенклатура.md, "Зворотна тара"; docs/взаєморозрахунки/регістр-зворотна-тара.md.
"""

import frappe
from frappe import _

from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Item"
STOCK = "stock"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if hasattr(doc, "set"):
        doc.set(key, value)
    else:
        doc[key] = value


def _clear(doc):
    _set(doc, "is_returnable_packaging", 0)
    _set(doc, "deposit_price", 0)


STOCK_ONLY = ("replenishment_method", "write_off_method")


@on_create(DOCTYPE)
def on_create_item(doc):
    """A new item: type «Запас», replenishment «Закупівля», VAT rate of the constant «Ставка ПДВ за замовчуванням» (NOM-01)."""
    from beeone_app.company.settings import get_setting

    if not _get(doc, "item_type"):
        _set(doc, "item_type", STOCK)
    if not _get(doc, "replenishment_method"):
        _set(doc, "replenishment_method", "purchase")
    if not _get(doc, "vat_rate"):
        rate = get_setting("default_vat_rate")
        if rate:
            _set(doc, "vat_rate", rate)
    _set_default_uom(doc)
    _show_base_unit(doc)


# docs/номенклатура/номенклатура.md, `stock_uom`: a card always has a unit, the user changes it when the goods are counted otherwise
DEFAULT_UOM = "штука"
TIME_UOM = "година"
TIME_TYPES = ("work", "operation")


def _set_default_uom(doc):
    """The usual unit of the item type, while the unit is empty or is the usual one of another type (a new card only)."""
    unit = TIME_UOM if _get(doc, "item_type") in TIME_TYPES else DEFAULT_UOM
    if _get(doc, "stock_uom") in (None, "", DEFAULT_UOM, TIME_UOM) and frappe.db.exists("UOM", unit):
        _set(doc, "stock_uom", unit)


def _show_base_unit(doc):
    """The first row of «Одиниці виміру» is the base unit with the factor 1."""
    if not hasattr(doc, "append") or _get(doc, "is_group"):
        return
    rows = _get(doc, "uom_rows", []) or []
    base = next((row for row in rows if _get(row, "is_base")), None)
    unit = _get(doc, "stock_uom")
    if base:
        _set(base, "uom", unit)
    elif unit:
        row = doc.append("uom_rows", {"is_base": 1, "uom": unit, "conversion_factor": 1})
        rows = [row, *[r for r in doc.get("uom_rows") if r is not row]]
        doc.set("uom_rows", rows)
        for idx, line in enumerate(rows, start=1):
            line.idx = idx


@on_change(DOCTYPE, "stock_uom")
def on_change_stock_uom(doc, row=None):
    _show_base_unit(doc)


@on_change(DOCTYPE, "item_name")
def on_change_item_name(doc, row=None):
    """The full name follows the name while it is empty or was equal to the previous name (typing)."""
    name = (_get(doc, "item_name") or "").strip()
    full = (_get(doc, "full_name") or "").strip()
    if not full or (name.startswith(full) or full.startswith(name)):
        _set(doc, "full_name", name)


@on_change(DOCTYPE, "item_type")
def on_change_item_type(doc, row=None):
    """A type other than "Запас" resets the returnable packaging, the stock-only fields and the batch accounting (NOM-02)."""
    if _get(doc, "item_type") != STOCK:
        _clear(doc)
        for name in STOCK_ONLY:
            _set(doc, name, None)
        for name in ("use_batches", "use_serial_numbers"):
            _set(doc, name, 0)
    elif not _get(doc, "replenishment_method"):
        _set(doc, "replenishment_method", "purchase")
    if _get(doc, "item_type") == "bundle":
        _set(doc, "use_variants", 0)
    if not _get(doc, "name") or not frappe.db.exists(DOCTYPE, doc.get("name")):
        _set_default_uom(doc)
        _show_base_unit(doc)


@on_change(DOCTYPE, "is_returnable_packaging")
def on_change_is_returnable_packaging(doc, row=None):
    """The deposit price is hidden without the flag, so it is reset with it."""
    if not int(_get(doc, "is_returnable_packaging", 0) or 0):
        _set(doc, "deposit_price", 0)


def check_returnable_packaging(doc, method=None):
    """Server side: the attributes belong to a stock element only; deposit price is not negative."""
    if int(_get(doc, "is_group", 0) or 0) or _get(doc, "item_type") != STOCK:
        _clear(doc)
        return
    if not int(_get(doc, "is_returnable_packaging", 0) or 0):
        _set(doc, "deposit_price", 0)
        return
    if (_get(doc, "deposit_price", 0) or 0) < 0:
        frappe.throw(_("Ціна застави не може бути від'ємною"))
