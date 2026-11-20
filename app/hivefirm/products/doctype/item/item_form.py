# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Returnable packaging flag and deposit price of Item (NOM-022).

Source of truth: docs/номенклатура/номенклатура.md, "Зворотна тара"; docs/взаєморозрахунки/регістр-зворотна-тара.md.
"""

import frappe
from frappe import _

from hivefirm.core.forms import on_change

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


@on_change(DOCTYPE, "item_type")
def on_change_item_type(doc, row=None):
    """A type other than "Запас" resets the returnable packaging flag and the deposit price."""
    if _get(doc, "item_type") != STOCK:
        _clear(doc)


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
