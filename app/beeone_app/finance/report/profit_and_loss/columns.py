"""Profit And Loss indicators and periodicity (FIN-365): share of income, gross profit, net result, margin, period columns."""

from decimal import ROUND_HALF_UP, Decimal

from frappe import _

from beeone_app.finance.report.profit_and_loss.calc import calculate_periods, period_parts

AMOUNT_PRECISION = 2
PERCENT_PRECISION = 1
INDICATORS = ("amount", "share", "gross_profit", "net_result", "margin")


def percent(part, whole):
    """part / whole in percent, half up to 0.1; None when there is no income."""
    if not whole:
        return None
    ratio = Decimal(str(part)) / Decimal(str(whole)) * 100
    return float(ratio.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def apply_indicators(rows):
    """Share of the block income on the article rows, margin on «Валовий прибуток»; none on the total rows (FIN-365).

    A block starts at a business line row (or «Усього»); its income is the amount of the group «Доходи».
    """
    income = 0
    for row in rows:
        if row.get("is_line_row"):
            income = 0
        elif row.get("is_group_row") and row.get("result_group") == "income":
            income = row["amount"]
        if row.get("is_total"):
            row["share"] = None
            row["margin"] = percent(row["gross_profit"], income) if "gross_profit" in row else None
            if row.get("amount", 0) < 0:
                row["negative"] = 1
        elif row.get("income_expense_item"):
            row["share"] = percent(row["amount"], income)
    return rows


def row_key(row, block=None):
    """The key of a row to put the periods beside it; `block` is the block row it belongs to (a block «Без підрозділу» and
    the block «Усього» have no business line and no department: without the block their rows would meet)."""
    owner = (block.get("row_label"), block.get("business_line") or block.get("department")) if block else None
    return (owner, row.get("business_line") or row.get("department"), row.get("result_group"), row.get("income_expense_item"),
            row["row_label"], row.get("indent"))


def keyed(rows):
    """[(row_key, row)] with the block of every row."""
    block = None
    out = []
    for row in rows:
        if row.get("is_line_row"):
            block = row
        out.append((row_key(row, block), row))
    return out


def get_columns(filters):
    from beeone_app.finance.report.profit_and_loss.variants import get_columns as get_variant_columns

    return get_variant_columns(filters)


def build_data(filters):
    """Rows of the whole range («Всього» and the indicators) with the values of every period beside."""
    from beeone_app.finance.report.profit_and_loss.variants import build_data as build_variant_data

    return build_variant_data(filters)
