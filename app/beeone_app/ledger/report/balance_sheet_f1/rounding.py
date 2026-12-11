# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-156 units and rounding of the financial statement F1 «Баланс» (docs/бухоблік/звіт-ф1-баланс.md › Оформлення).

«тис. грн»: every line is divided by 1000 and rounded separately to a whole number (half up); the lines that only
add up other lines (1000, 1010, 1095, 1195, 1300, 1495, 1595, 1695, 1900 ...) are computed from the rounded
components. The rounding difference 1300 − 1900 is moved to 1190 or 1690, to the one with the larger amount
(1690 on a tie). The difference is the one of the rounding only: when the exact amounts already differ (1300 ≠ 1900 to the
kopeck) nothing is moved, so the form shows the difference and the check «Актив не дорівнює пасиву» names it (T-2814).
«грн»: kopecks are kept, nothing is rounded or adjusted.
"""

from decimal import ROUND_HALF_UP, Decimal

from beeone_app.ledger.report.balance_sheet_f1.formulas import parse_formula

THOUSAND_UAH = "тис. грн"
UAH = "грн"

ASSET_TOTAL = "1300"
LIABILITY_TOTAL = "1900"
ASSET_LINE = "1190"
LIABILITY_LINE = "1690"
MAX_ADJUSTMENT = 5
EXACT_TOLERANCE = Decimal("0.005")


def round_amount(value, unit) -> Decimal:
    """Amount in the unit of the report: whole thousands (half up) or kopecks."""
    if unit == UAH:
        return Decimal(value).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return (Decimal(value) / 1000).quantize(Decimal(1), ROUND_HALF_UP)


def _is_total(terms):
    return all("ref" in t or "number" in t for t in terms)


def _compute(parsed, rounded, overrides):
    """Values of all lines: total lines from their components, other lines are the rounded ``rounded``."""
    values = {}

    def value_of(code):
        if code in values:
            return values[code]
        terms = parsed[code]
        if code in overrides:
            result = overrides[code]
        elif _is_total(terms):
            result = sum((t["sign"] * (value_of(t["ref"]) if "ref" in t else t["number"]) for t in terms), Decimal(0))
        else:
            result = rounded[code]
        values[code] = result
        return result

    for code in parsed:
        value_of(code)
    return values


def adjust_difference(parsed, rounded, values):
    """Move the difference 1300 − 1900 to 1190 or 1690; returns the new values of all lines."""
    diff = values[ASSET_TOTAL] - values[LIABILITY_TOTAL]
    if diff == 0 or abs(diff) > MAX_ADJUSTMENT:
        return values
    if abs(values[ASSET_LINE]) > abs(values[LIABILITY_LINE]):
        overrides = {ASSET_LINE: values[ASSET_LINE] - diff}
    else:
        overrides = {LIABILITY_LINE: values[LIABILITY_LINE] + diff}
    return _compute(parsed, rounded, overrides)


def is_exact_balanced(raw) -> bool:
    """1300 = 1900 before the rounding, to the kopeck."""
    return abs(Decimal(raw[ASSET_TOTAL]) - Decimal(raw[LIABILITY_TOTAL])) < EXACT_TOLERANCE


def round_column(lines, raw, unit) -> dict[str, Decimal]:
    """Values of one column in the unit; ``raw`` is ``{code: exact amount}``, ``lines`` the catalog."""
    parsed = {str(line[0]): parse_formula(line[2]) for line in lines}
    rounded = {code: round_amount(raw[code], unit) for code in parsed}
    if unit == UAH:
        return {code: Decimal(raw[code]).quantize(Decimal("0.01"), ROUND_HALF_UP) for code in parsed}
    values = _compute(parsed, rounded, {})
    if ASSET_TOTAL in parsed and LIABILITY_TOTAL in parsed and is_exact_balanced(raw):
        values = adjust_difference(parsed, rounded, values)
    return values


def round_columns(lines, evaluated, unit) -> dict[str, dict[str, Decimal]]:
    """``{code: {"opening": …, "closing": …}}`` in the unit of the report."""
    columns = {}
    for column in ("opening", "closing"):
        columns[column] = round_column(lines, {code: v[column] for code, v in evaluated.items()}, unit)
    return {code: {column: columns[column][code] for column in columns} for code in evaluated}
