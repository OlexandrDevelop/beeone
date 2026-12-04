"""Gross Profit Report figures (PRD-180): revenue, cost, profit, margin, markup, profit per unit, profit share.

Source: docs/продажі/звіт-валовий-прибуток.md (Колонки). Indirect costs are not part of the gross profit:
gross_profit = revenue (excl. VAT) − cost of the sold stock. Percent and per-unit figures are None (empty) when
the divisor is 0 and are always derived from the sums of the row or group, never averaged.
"""

SUM_FIELDS = ("revenue", "cost", "gross_profit", "qty", "profit_share")


def _num(value) -> float:
    return float(value or 0)


def _ratio(numerator, divisor, factor=1):
    divisor = _num(divisor)
    if not divisor:
        return None
    return _num(numerator) * factor / divisor


def derive(revenue, cost, qty) -> dict:
    """Figures derived from the three sums of a row or a group."""
    revenue, cost, qty = _num(revenue), _num(cost), _num(qty)
    profit = revenue - cost
    return {
        "revenue": revenue,
        "cost": cost,
        "gross_profit": profit,
        "margin_percent": _ratio(profit, revenue, 100),
        "markup_percent": _ratio(profit, cost, 100),
        "qty": qty,
        "profit_per_unit": _ratio(profit, qty),
    }


def build_row(register_row) -> dict:
    """A report row from a register row (sums `amount`, `cost`, `qty`)."""
    return derive(register_row.get("amount"), register_row.get("cost"), register_row.get("qty"))


def add_profit_share(rows, total_profit=None) -> list:
    """Sets `profit_share` = gross_profit / total profit × 100 (None when the total is 0)."""
    if total_profit is None:
        total_profit = sum(_num(row.get("gross_profit")) for row in rows)
    for row in rows:
        row["profit_share"] = _ratio(row.get("gross_profit"), total_profit, 100)
    return rows


def group_total(rows, total_profit=None) -> dict:
    """Subtotal of a group: sums for revenue, cost, gross_profit, qty; percent and per-unit figures are derived
    from those sums."""
    total = derive(
        sum(_num(r.get("revenue")) for r in rows),
        sum(_num(r.get("cost")) for r in rows),
        sum(_num(r.get("qty")) for r in rows),
    )
    total["profit_share"] = (
        _ratio(total["gross_profit"], total_profit, 100)
        if total_profit is not None
        else sum(_num(r.get("profit_share")) for r in rows) if rows else None
    )
    return total


def convert(rows, factor) -> list:
    """Display currency: money figures × factor; ratios, qty and shares are unchanged."""
    for row in rows:
        for field in ("revenue", "cost", "gross_profit", "profit_per_unit"):
            if row.get(field) is not None:
                row[field] = _num(row[field]) * factor
    return rows
