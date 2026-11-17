# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Conversion of money, quantity and VAT for the fiscal providers (ROZ-030).

Single source of truth: docs/роздріб/фіскальні-пристрої.md. Money is in minor units (kopecks), quantity in thousandths.
"""

from decimal import ROUND_HALF_UP, Decimal

from frappe import _

from frappe.beeone.providers.fiscal import FiscalError

VAT_GROUPS = {20: "А", 7: "Б", 0: "В"}
NO_VAT_GROUP = "Г"


def _decimal(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value or 0))


def to_minor(amount) -> int:
    """Hryvnias to kopecks, rounding half up: 12.345 -> 1235."""
    return int((_decimal(amount) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def from_minor(value) -> Decimal:
    return Decimal(int(value)) / 100


def to_thousandths(qty) -> int:
    """Quantity to thousandths: 2.5 -> 2500."""
    return int((_decimal(qty) * 1000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def vat_group(rate) -> str:
    """20 -> А, 7 -> Б, 0 -> В, no VAT (None) -> Г."""
    if rate is None:
        return NO_VAT_GROUP
    value = _decimal(rate)
    if value == value.to_integral_value() and int(value) in VAT_GROUPS:
        return VAT_GROUPS[int(value)]
    shown = int(value) if value == value.to_integral_value() else value.normalize()
    raise FiscalError(_("Ставку ПДВ {0}% не відображено в групах провайдера").format(shown))


def local_fiscal_code(register_code, shift_name, seq) -> str:
    """Code given by the cash module to an offline receipt: OFF-<register>-<shift>-<seq:05d>."""
    return f"OFF-{register_code}-{shift_name}-{int(seq):05d}"
