# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Expense Report line amounts (GRO-183): algorithm А2 for the «Запаси» rows, reused by the «Витрати» rows (GRO-184).

Source: docs/гроші/авансовий-звіт.md (Алгоритми › А2). All amounts are rounded half-up to 0.01.
"""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def _d(value):
    return Decimal(str(value or 0))


def _round(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def round_price(price):
    """The price is kept with two places."""
    return _round(_d(price))


def calc_line(base, rate, includes_vat, base_is_qty_price=True, vat_payer=True):
    """А2: (amount, vat_amount, total) of a line.

    `base` is `(qty, price)` when `base_is_qty_price`, else the typed base amount (a manual change of the amount).
    Prices without VAT: amount = base, vat = amount × rate / 100, total = amount + vat.
    Prices with VAT: total = base, vat = total × rate / (100 + rate), amount = total − vat.
    A non-payer has vat = 0 and total = amount.
    """
    if base_is_qty_price:
        qty, price = base
        base_amount = _round(_d(qty) * _d(price))
    else:
        base_amount = _round(_d(base))
    rate = _d(rate) if vat_payer else Decimal(0)
    if rate <= 0:
        return base_amount, ZERO, base_amount
    if includes_vat:
        vat = _round(base_amount * rate / (100 + rate))
        return base_amount - vat, vat, base_amount
    vat = _round(base_amount * rate / 100)
    return base_amount, vat, base_amount + vat


def price_from_amount(amount, qty):
    """price = amount / qty rounded to 0.01; None when qty is empty (no division by zero)."""
    qty = _d(qty)
    if qty == 0:
        return None
    return _round(_d(amount) / qty)
