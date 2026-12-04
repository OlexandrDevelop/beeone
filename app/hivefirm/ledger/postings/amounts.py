# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting amounts in the accounting currency (docs/бухоблік/проводки-документів.md, А3).

Pure Decimal arithmetic: conversion by the document rate, rounding difference of a document, advance offsets at the advance rate.
"""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def to_base(amount, currency, rate, multiplicity, company_currency) -> Decimal:
    """Amount in the accounting currency: unchanged for the company currency, else round(amount × rate / multiplicity, 2) half-up.

    The sign is kept (a storno amount converts as a negative one); the half goes away from zero.
    """
    amount = _d(amount)
    if not currency or currency == company_currency:
        return _round(amount)
    return _round(amount * _d(rate) / (_d(multiplicity) or Decimal(1)))


def fix_rounding(entries: list[dict], document_total_base) -> list[dict]:
    """Make Σ entry amounts equal to the document total in the accounting currency.

    The difference goes to the largest entry (the first of equals); entries are changed in place and returned.
    """
    if not entries:
        return entries
    diff = _round(_d(document_total_base)) - sum((_d(e.get("amount")) for e in entries), Decimal(0))
    if diff == 0:
        return entries
    largest = max(entries, key=lambda e: abs(_d(e.get("amount"))))
    largest["amount"] = _round(_d(largest.get("amount")) + diff)
    return entries


def _field(movement, name):
    if isinstance(movement, dict):
        return movement.get(name)
    return getattr(movement, name, None)


def advance_amount(movement) -> Decimal:
    """Advance offset in the accounting currency at the rate of the advance, never at the rate of the document (А3).

    Takes the stored base amount of the advance movement (``amount_base``); when it is absent, converts the currency amount
    (``amount``) by the advance's own ``rate`` / ``multiplicity``.
    """
    base = _field(movement, "amount_base")
    if base is not None:
        return _round(_d(base))
    mult = _d(_field(movement, "multiplicity")) or Decimal(1)
    return _round(_d(_field(movement, "amount")) * _d(_field(movement, "rate")) / mult)
