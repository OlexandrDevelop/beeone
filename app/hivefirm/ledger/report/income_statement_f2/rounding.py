# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-166 units and rounding of the financial statement F2 (docs/бухоблік/звіт-ф2-фінансові-результати.md › Оформлення).

«тис. грн»: every line is divided by 1000 and rounded separately to a whole number (half up); the result lines
(2090, 2095, 2190, 2195, 2290, 2295, 2350, 2355, 2465, 2550) are computed from the rounded components. Unlike F1 the
differences are not adjusted. «грн»: kopecks are kept, nothing is rounded.
"""

from decimal import ROUND_HALF_UP, Decimal

THOUSAND_UAH = "тис. грн"
UAH = "грн"

SECTION2_ZEROS = ("2400", "2405", "2410", "2415", "2445")
ELEMENTS = ("2500", "2505", "2510", "2515", "2520")


def round_amount(value, unit) -> Decimal:
    """Amount in the unit of the report: whole thousands (half up) or kopecks."""
    value = Decimal(str(value))
    if unit == UAH:
        return value.quantize(Decimal("0.01"), ROUND_HALF_UP)
    return (value / 1000).quantize(Decimal(1), ROUND_HALF_UP)


def _split(value):
    """(profit, loss) of a signed result."""
    return max(value, Decimal(0)), max(-value, Decimal(0))


def round_column(raw, unit) -> dict[str, Decimal]:
    """Values of one column in the unit; ``raw`` is ``{code: exact amount}`` of all lines."""
    values = {code: round_amount(amount, unit) for code, amount in raw.items()}
    if unit == UAH:
        return values

    def get(code):
        return values.get(code, Decimal(0))

    # the formulas of the docs, over the rounded components (no adjustment of the differences)
    values["2090"], values["2095"] = _split(get("2000") - get("2050"))
    operating = get("2090") - get("2095") + get("2120") - get("2130") - get("2150") - get("2180")
    values["2190"], values["2195"] = _split(operating)
    before_tax = (
        get("2190") - get("2195") + get("2200") + get("2220") + get("2240") - get("2250") - get("2255") - get("2270")
    )
    values["2290"], values["2295"] = _split(before_tax)
    net = get("2290") - get("2295") - get("2300") + get("2305")
    values["2350"], values["2355"] = _split(net)
    if "2450" in values:
        values["2450"] = sum((get(code) for code in SECTION2_ZEROS), Decimal(0))
        values["2460"] = values["2450"] - get("2455")
        values["2465"] = get("2350") - get("2355") + values["2460"]
    if "2550" in values:
        values["2550"] = sum((get(code) for code in ELEMENTS), Decimal(0))
    return values


def round_rows(rows, unit):
    """Rows of the report with ``current`` and ``previous`` in the unit (floats for the report grid)."""
    columns = {
        column: round_column({row["line_code"]: row[column] for row in rows}, unit) for column in ("current", "previous")
    }
    for row in rows:
        for column, values in columns.items():
            row[column] = float(values[row["line_code"]])
    return rows
