# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Retail amounts (ROZ-073): row and document amounts of a receipt, shared with POS Return and the retail report.

Single source of truth: docs/роздріб/чек.md. Prices include VAT; every step rounds to the kopeck, half up.
"""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def dec(value) -> Decimal:
    return Decimal(str(value or 0))


def round2(value) -> Decimal:
    return dec(value).quantize(CENT, rounding=ROUND_HALF_UP)


def discount_from_percent(gross, percent) -> Decimal:
    return round2(dec(gross) * dec(percent) / 100)


def percent_from_amount(gross, amount) -> Decimal:
    gross = dec(gross)
    if not gross:
        return Decimal("0.00")
    return round2(dec(amount) / gross * 100)


def row_amounts(qty, price, discount_amount, vat_rate_percent) -> dict:
    """amount = round(qty × price) − discount; vat = round(amount × r / (100 + r)); total = amount."""
    gross = round2(dec(qty) * dec(price))
    amount = gross - dec(discount_amount)
    rate = dec(vat_rate_percent)
    vat_amount = round2(amount * rate / (100 + rate)) if rate else Decimal("0.00")
    return {"amount": amount, "vat_amount": vat_amount, "total": amount}


def gross_of(qty, price) -> Decimal:
    return round2(dec(qty) * dec(price))


def document_totals(rows) -> dict:
    """document_amount = Σ total; vat_amount = Σ vat_amount; discount_amount = Σ discount_amount."""
    rows = list(rows)

    def _sum(field):
        return sum((dec(r.get(field)) for r in rows), Decimal("0.00"))

    return {
        "document_amount": _sum("total"),
        "vat_amount": _sum("vat_amount"),
        "discount_amount": _sum("discount_amount"),
    }
