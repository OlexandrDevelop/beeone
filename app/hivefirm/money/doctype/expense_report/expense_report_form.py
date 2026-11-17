# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Expense Report: the «Запаси» columns Сума, Ставка ПДВ, ПДВ, Всього, Постачальник, Документ постачальника (GRO-183).

Source: docs/гроші/авансовий-звіт.md (Алгоритми › А2; Поведінка полів › ТЧ Запаси).
"""

import frappe

from hivefirm.core.forms import on_change
from hivefirm.money.algorithms_expense_report import calc_line, price_from_amount, round_price

DOCTYPE = "Expense Report"


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _set(row, key, value):
    if isinstance(row, dict):
        row[key] = value
    else:
        setattr(row, key, value)


def _vat_payer(doc) -> bool:
    organization = doc.get("organization")
    if not organization:
        return False
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    return bool(
        frappe.db.get_value(
            "Accounting Policy",
            {"organization": organization, "valid_from": ["<=", date]},
            "vat_payer",
            order_by="valid_from desc",
        )
    )


def _rate_percent(row) -> float:
    rate = _get(row, "vat_rate")
    return frappe.db.get_value("VAT Rate", rate, "rate") or 0 if rate else 0


def _store(row, amount, vat, total):
    _set(row, "amount", float(amount))
    _set(row, "vat_amount", float(vat))
    _set(row, "total", float(total))


def recalc_row(doc, row, vat_payer=None):
    """А2 from qty × price; the price is kept with two places."""
    if row is None:
        return
    price = round_price(_get(row, "price"))
    _set(row, "price", float(price))
    payer = _vat_payer(doc) if vat_payer is None else vat_payer
    _store(row, *calc_line((_get(row, "qty"), price), _rate_percent(row), doc.get("amount_includes_vat"), True, payer))


def recalc_vat(doc, row):
    """Recalculates `vat_amount` and `total` from the current `amount` (it is the base, as typed)."""
    if row is None:
        return
    payer = _vat_payer(doc)
    _store(
        row,
        *calc_line(_get(row, "amount"), _rate_percent(row), doc.get("amount_includes_vat"), False, payer),
    )


@on_change(DOCTYPE, "inventory.qty")
def on_qty_change(doc, row=None):
    recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.price")
def on_price_change(doc, row=None):
    recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.amount")
def on_amount_change(doc, row=None):
    """A manual amount sets the price (amount / qty, 0.01) and recalculates VAT and the total."""
    if row is None:
        return
    amount = _get(row, "amount") or 0
    if amount < 0:
        amount = 0
    price = price_from_amount(amount, _get(row, "qty"))
    if price is not None:
        _set(row, "price", float(price))
    _set(row, "amount", float(amount))
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.vat_rate")
def on_vat_rate_change(doc, row=None):
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.vat_amount")
def on_vat_amount_change(doc, row=None):
    """Read-only: a typed value is put back."""
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.total")
def on_total_change(doc, row=None):
    """Read-only: a typed value is put back."""
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.item")
def on_item_change(doc, row=None):
    """The VAT rate of the row is the rate of the item (for a VAT payer); the amounts follow."""
    if row is None:
        return
    item = _get(row, "item")
    rate = frappe.db.get_value("Item", item, "vat_rate") if item else None
    _set(row, "vat_rate", rate if rate and _vat_payer(doc) else None)
    recalc_row(doc, row)


@on_change(DOCTYPE, "amount_includes_vat")
def on_includes_vat_change(doc, row=None):
    payer = _vat_payer(doc)
    for line in doc.get("inventory") or []:
        recalc_row(doc, line, payer)
