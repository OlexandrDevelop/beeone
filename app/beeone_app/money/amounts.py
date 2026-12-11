# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Pure money arithmetic of the payment documents (GRO-105): settlement amount, reverse rate, VAT, debt/advance split.

Source: docs/гроші/надходження-в-касу.md (алгоритми А2, А3, А5). All amounts are rounded half-up to 0.01.
"""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
RATE_PLACES = Decimal("0.000001")


def _d(value):
    return Decimal(str(value or 0))


def _round(value, step=CENT):
    return value.quantize(step, rounding=ROUND_HALF_UP)


def share(amount, part, whole) -> float:
    """amount × part / whole, half-up to 0.01 (the proportional part of a payment); 0 for an empty whole."""
    whole = _d(whole)
    return float(_round(_d(amount) * _d(part) / whole)) if whole else 0.0


def base_amount(amount, rate, mult) -> float:
    """The amount in the accounting currency: amount × rate / mult, half-up to 0.01 (T-2823: not the float round)."""
    mult = _d(mult) or Decimal(1)
    return float(_round(_d(amount) * (_d(rate) or Decimal(1)) / mult))


def settlement_amount(payment, rate, mult, srate, smult):
    """А2: payment × rate / mult / (srate / smult); 0 when the settlement rate is not positive."""
    payment, rate, srate = _d(payment), _d(rate), _d(srate)
    mult, smult = _d(mult) or Decimal(1), _d(smult) or Decimal(1)
    if srate <= 0:
        return Decimal("0.00")
    return _round(payment * rate / mult / (srate / smult))


def settlement_rate_back(payment, rate, mult, settlement_amount, smult):
    """А2 reverse: the settlement rate that gives the typed settlement amount; None when it cannot be found."""
    payment, rate, amount = _d(payment), _d(rate), _d(settlement_amount)
    mult, smult = _d(mult) or Decimal(1), _d(smult) or Decimal(1)
    if amount <= 0 or payment <= 0:
        return None
    return _round(payment * rate / mult / amount * smult, RATE_PLACES)


def vat_amount(payment, rate_percent):
    """А5: VAT included in the payment amount: payment × rate / (100 + rate)."""
    payment, rate = _d(payment), _d(rate_percent)
    if rate <= 0 or payment <= 0:
        return Decimal("0.00")
    return _round(payment * rate / (100 + rate))


def split_debt_advance(payment, debt):
    """А3: [("debt", x), ("advance", y)] without the empty parts; a negative debt counts as none."""
    payment, debt = _d(payment), max(_d(debt), Decimal(0))
    paid_debt = min(payment, debt)
    parts = []
    if paid_debt > 0:
        parts.append(("debt", paid_debt))
    if payment - paid_debt > 0:
        parts.append(("advance", payment - paid_debt))
    return parts
