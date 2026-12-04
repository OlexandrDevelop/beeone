# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Receipt discounts (ROZ-074, А3): automatic → discount card → manual; the document discount; role limits.

Source of truth: docs/роздріб/чек.md, «Алгоритми › А3 Знижки». The automatic and the card discounts are not summed:
the largest of them wins (an equal percent goes to the automatic one). A manual discount replaces both.
"""

import frappe
from frappe.utils import getdate, nowdate

from beeone_app.retail import amounts, pricing_adapter

CASHIER_ROLE = "Касир"
MANAGER_ROLES = ("Керівник", "Адміністратор")
CASHIER_LIMIT = 20
MANAGER_LIMIT = 100
LIMIT_EXCEEDED = "Знижка {0} % перевищує дозволену для вашої ролі ({1} %)"
MANUAL_FLAG = "manual_discount"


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


def _rows(doc):
    return _get(doc, "inventory", []) or []


# ---------------------------------------------------------------- manual flag (service attribute, not a DB column)


def is_manual(row) -> bool:
    if isinstance(row, dict):
        return bool(row.get(MANUAL_FLAG))
    return bool(getattr(row, "__dict__", {}).get(MANUAL_FLAG))


def mark_manual(row, value=True):
    if isinstance(row, dict):
        row[MANUAL_FLAG] = value
    else:
        row.__dict__[MANUAL_FLAG] = value


# ---------------------------------------------------------------- limits


def discount_limit() -> int:
    """The largest manual discount percent of the current user by role."""
    if frappe.session.user == "Administrator":
        return MANAGER_LIMIT
    roles = set(frappe.get_roles())
    if roles & set(MANAGER_ROLES):
        return MANAGER_LIMIT
    return CASHIER_LIMIT


def _fmt(percent) -> str:
    value = amounts.dec(percent)
    return str(int(value)) if value == value.to_integral_value() else str(value.normalize())


def check_limit(percent, manager_override=False):
    """Throw when the manual percent is over the limit of the role; the manager PIN (override) lifts it once."""
    if manager_override:
        return
    limit = discount_limit()
    if amounts.dec(percent) > limit:
        frappe.throw(LIMIT_EXCEEDED.format(_fmt(percent), limit))


# ---------------------------------------------------------------- amounts


def _rate_percent(row):
    vat_rate = _get(row, "vat_rate")
    return (frappe.db.get_value("VAT Rate", vat_rate, "rate") or 0) if vat_rate else 0


def _recalc_row(row):
    result = amounts.row_amounts(
        _get(row, "qty"), _get(row, "price"), _get(row, "discount_amount"), _rate_percent(row)
    )
    for field, value in result.items():
        _set(row, field, float(value))


def _recalc_totals(doc):
    for field, value in amounts.document_totals(_rows(doc)).items():
        _set(doc, field, float(value))


# ---------------------------------------------------------------- А3


def recalc_discounts(doc):
    """Percent of every row without a manual discount = max(automatic, card); then the amounts and the totals."""
    card = _get(doc, "discount_card")
    day = getdate(_get(doc, "posting_date") or nowdate())
    card_percent = amounts.dec(pricing_adapter.card_percent(card, day)) if card else amounts.dec(0)
    autos = pricing_adapter.get_auto_discounts(doc) or {}
    for index, row in enumerate(_rows(doc), start=1):
        if is_manual(row):
            _recalc_row(row)
            continue
        auto_percent, auto_name = autos.get(index, (0, None))
        auto_percent = amounts.dec(auto_percent)
        if auto_name and auto_percent > 0 and auto_percent >= card_percent:
            percent, name = auto_percent, auto_name
        else:
            percent, name = card_percent, None
        _set(row, "auto_discount", name)
        _set(row, "discount_percent", float(percent))
        _set(row, "discount_amount", float(amounts.discount_from_percent(amounts.gross_of(
            _get(row, "qty"), _get(row, "price")), percent)))
        _recalc_row(row)
    _recalc_totals(doc)


def set_manual_row_discount(doc, row, percent=None, amount=None, manager_override=False):
    """The user's own discount of a row: checked against the role limit, replaces the automatic and card ones."""
    gross = amounts.gross_of(_get(row, "qty"), _get(row, "price"))
    if amount is not None:
        amount = amounts.round2(amount)
        percent = amounts.percent_from_amount(gross, amount)
    else:
        percent = amounts.dec(percent)
        amount = amounts.discount_from_percent(gross, percent)
    check_limit(percent, manager_override)
    mark_manual(row)
    _set(row, "auto_discount", None)
    _set(row, "discount_percent", float(percent))
    _set(row, "discount_amount", float(amount))
    _recalc_row(row)


def apply_document_discount(doc, percent=None, amount=None, manager_override=False):
    """Discount of the whole receipt: spread over the rows in proportion to the row amount before discount;
    the kopeck remainder goes to the last row; the rows become manual."""
    rows = _rows(doc)
    grosses = [amounts.gross_of(_get(r, "qty"), _get(r, "price")) for r in rows]
    total = sum(grosses, amounts.dec(0))
    if amount is None:
        percent = amounts.dec(percent)
        amount = amounts.discount_from_percent(total, percent)
    else:
        amount = amounts.round2(amount)
        percent = amounts.percent_from_amount(total, amount)
    check_limit(percent, manager_override)
    left = amount
    for position, (row, gross) in enumerate(zip(rows, grosses)):
        if position == len(rows) - 1:
            share = left
        else:
            share = amounts.round2(amount * gross / total) if total else amounts.dec(0)
        left -= share
        mark_manual(row)
        _set(row, "auto_discount", None)
        _set(row, "discount_amount", float(share))
        _set(row, "discount_percent", float(amounts.percent_from_amount(gross, share)))
        _recalc_row(row)
    _recalc_totals(doc)
