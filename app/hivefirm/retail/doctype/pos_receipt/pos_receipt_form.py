# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Receipt: «При зміні» of the «Запаси» columns and the document totals (ROZ-073)."""

import frappe

from hivefirm.core.forms import on_change, totals
from hivefirm.retail import amounts

DOCTYPE = "POS Receipt"
MANAGER_ROLE = "Керівник"
VAT_RATE_MANAGER_ONLY = "Змінювати ставку ПДВ у чеку може лише керівник"


def _get(obj, field, default=None):
    value = obj.get(field) if hasattr(obj, "get") else getattr(obj, field, None)
    return default if value is None else value


def _set(obj, field, value):
    if isinstance(obj, dict):
        obj[field] = value
    elif hasattr(obj, "set") and callable(obj.set):
        obj.set(field, value)
    else:
        setattr(obj, field, value)


def _rate_percent(row):
    vat_rate = _get(row, "vat_rate")
    if not vat_rate:
        return 0
    return frappe.db.get_value("VAT Rate", vat_rate, "rate") or 0


def _gross(row):
    return amounts.gross_of(_get(row, "qty"), _get(row, "price"))


def _recalc_amounts(row):
    result = amounts.row_amounts(
        _get(row, "qty"), _get(row, "price"), _get(row, "discount_amount"), _rate_percent(row)
    )
    for field, value in result.items():
        _set(row, field, float(value))


def _recalc_row_by_percent(row):
    discount = amounts.discount_from_percent(_gross(row), _get(row, "discount_percent"))
    _set(row, "discount_amount", float(discount))
    _recalc_amounts(row)


def _recalc_vat_only(row):
    result = amounts.row_amounts(
        _get(row, "qty"), _get(row, "price"), _get(row, "discount_amount"), _rate_percent(row)
    )
    _set(row, "vat_amount", float(result["vat_amount"]))
    _set(row, "total", float(result["total"]))


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is not None:
        _recalc_row_by_percent(row)


@on_change(DOCTYPE, "inventory.price")
def on_change_price(doc, row=None):
    if row is not None:
        _recalc_row_by_percent(row)


@on_change(DOCTYPE, "inventory.discount_percent")
def on_change_discount_percent(doc, row=None):
    if row is not None:
        _recalc_row_by_percent(row)


@on_change(DOCTYPE, "inventory.discount_amount")
def on_change_discount_amount(doc, row=None):
    if row is None:
        return
    percent = amounts.percent_from_amount(_gross(row), _get(row, "discount_amount"))
    _set(row, "discount_percent", float(percent))
    _recalc_amounts(row)


@on_change(DOCTYPE, "inventory.vat_rate")
def on_change_vat_rate(doc, row=None):
    if row is None:
        return
    if frappe.session.user != "Administrator" and MANAGER_ROLE not in frappe.get_roles():
        frappe.throw(VAT_RATE_MANAGER_ONLY, exc=frappe.PermissionError)
    _recalc_vat_only(row)


def recalc_vat(doc):
    """Reset the rate of every row from its item (or «Без ПДВ» for a non-taxable receipt) and recompute VAT."""
    exempt = None
    if _get(doc, "vat_taxation") == "not_taxable":
        exempt = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    for row in _get(doc, "inventory", []):
        item = _get(row, "item")
        rate = exempt or (frappe.db.get_value("Item", item, "vat_rate") if item else None) or _get(row, "vat_rate")
        _set(row, "vat_rate", rate)
        _recalc_vat_only(row)
    _recalc_totals(doc)


def _renumber(doc):
    for index, row in enumerate(_get(doc, "inventory", []), start=1):
        _set(row, "idx", index)


def _recalc_totals(doc):
    result = amounts.document_totals(_get(doc, "inventory", []))
    for field, value in result.items():
        _set(doc, field, float(value))


@totals(DOCTYPE)
def calc_pos_receipt_totals(doc):
    _renumber(doc)
    _recalc_totals(doc)
