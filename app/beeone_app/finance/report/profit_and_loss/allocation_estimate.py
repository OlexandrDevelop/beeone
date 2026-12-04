"""Profit And Loss (FIN-362): estimate of the distribution of indirect expenses for months without a closing.

Done per organization and month, by the distribution method of the item, like the closing step «Розподіл витрат».
Nothing is written to the registers.
"""

from frappe.utils import flt

from beeone_app.finance.enums import result_group_of

AMOUNT_PRECISION = 2
SMALLEST_UNIT = 0.01


def _group(row):
    return result_group_of(row["item_kind"], row.get("expense_class"), row.get("predefined_id"))


def _bases(rows):
    """{business_line: {"title", "by_revenue", "by_gross_profit", "by_direct_costs", "by_cost_of_goods"}} of non-overhead lines."""
    lines = {}
    for row in rows:
        if row["is_overhead"]:
            continue
        line = lines.setdefault(
            row["business_line"],
            {"title": row.get("business_line_title") or row["business_line"], "revenue": 0.0, "cost": 0.0, "direct": 0.0},
        )
        group = _group(row)
        if group == "income":
            line["revenue"] += flt(row["income"])
        elif group == "cost_of_goods":
            line["cost"] += flt(row["expense"])
        elif group == "direct_expense":
            line["direct"] += flt(row["expense"])
    for line in lines.values():
        line["by_revenue"] = line["revenue"]
        line["by_gross_profit"] = line["revenue"] - line["cost"]
        line["by_direct_costs"] = line["direct"]
        line["by_cost_of_goods"] = line["cost"]
    return lines


def _split(amount, bases):
    """[(business_line, share amount)] of the amount by the bases; the rounding remainder goes to the largest base.

    `bases` is [(title, business_line, base)] with base > 0 only; equal bases — the first by title.
    """
    total = sum(base for _title, _line, base in bases)
    parts = {line: flt(amount * base / total, AMOUNT_PRECISION) for _title, line, base in bases}
    remainder = flt(amount - sum(parts.values()), AMOUNT_PRECISION)
    if abs(remainder) >= SMALLEST_UNIT / 2:
        largest = max(sorted(bases, key=lambda b: (b[0], b[1])), key=lambda b: b[2])
        parts[largest[1]] = flt(parts[largest[1]] + remainder, AMOUNT_PRECISION)
    return list(parts.items())


def estimate(rows, month=None):
    """Allocations of the indirect expenses of one organization and one month.

    `rows` — register totals of that organization and month per (business line, item): business_line,
    business_line_title, is_overhead, item, item_kind, expense_class, predefined_id, distribution_method,
    income, expense. Returns [{"source_line", "item", "business_line", "amount"}]: `amount` moves from the
    overhead `source_line` to the recipient `business_line`. Expenses without recipients and with the method
    `none` are not moved.
    """
    bases = _bases(rows)
    allocations = []
    for row in rows:
        method = row.get("distribution_method") or "none"
        if not (
            row["is_overhead"]
            and row["item_kind"] == "expense"
            and row.get("expense_class") == "indirect"
            and method != "none"
        ):
            continue
        amount = flt(row["expense"], AMOUNT_PRECISION)
        recipients = [
            (line["title"], name, line[method]) for name, line in bases.items() if line[method] > 0
        ]
        if not amount or not recipients:
            continue
        for business_line, part in _split(amount, recipients):
            if part:
                allocations.append(
                    {"source_line": row["business_line"], "item": row["item"], "business_line": business_line, "amount": part}
                )
    return allocations
