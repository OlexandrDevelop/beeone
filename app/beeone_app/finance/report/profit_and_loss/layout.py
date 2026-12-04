"""Profit And Loss rows (FIN-361): groups of the result in the fixed order, gross profit and net result."""

from frappe import _
from frappe.utils import flt

from beeone_app.finance.enums import label

AMOUNT_PRECISION = 2

# result groups before and after the gross profit row
GROUPS_TO_GROSS = ("income", "cost_of_goods")
GROUPS_AFTER_GROSS = ("direct_expense", "allocated_expense", "other", "exchange_difference")


def _share(amount, income):
    return flt(amount / income * 100, 1) if income else 0.0


def _signed_sum(items):
    return flt(sum(i["sign"] * i["amount"] for i in items), AMOUNT_PRECISION)


def build_block(items, indent=0, scope=None):
    """Rows of one block (a business line or the whole report): groups, «Валовий прибуток», «Чистий фінансовий результат».

    Empty groups are skipped, gross profit and net result are always present.
    """
    rows = []
    income = flt(sum(i["amount"] for i in items if i["group"] == "income"), AMOUNT_PRECISION)
    cost = flt(sum(i["amount"] for i in items if i["group"] == "cost_of_goods"), AMOUNT_PRECISION)
    gross = flt(income - cost, AMOUNT_PRECISION)
    net = _signed_sum(items)

    def add_group(group):
        members = [i for i in items if i["group"] == group]
        if not members:
            return
        total = _signed_sum(members) if group == "exchange_difference" else flt(sum(i["amount"] for i in members), AMOUNT_PRECISION)
        rows.append({"row_label": _(label("result_group", group)), "indent": indent, "result_group": group, "amount": total, "is_group_row": 1})
        for member in members:
            rows.append(
                {
                    "row_label": member["item_title"], "indent": indent + 1, "result_group": group,
                    "income_expense_item": member["item"], "amount": member["amount"],
                    "share": _share(member["amount"], income),
                }
            )

    for group in GROUPS_TO_GROSS:
        add_group(group)
    rows.append(
        {"row_label": _("Валовий прибуток"), "indent": indent, "is_total": 1, "bold": 1,
         "amount": gross, "gross_profit": gross, "margin": _share(gross, income)}
    )
    for group in GROUPS_AFTER_GROSS:
        add_group(group)
    rows.append(
        {"row_label": _("Чистий фінансовий результат"), "indent": indent, "is_total": 1, "bold": 1,
         "amount": net, "net_result": net, "share": _share(net, income)}
    )
    return rows


def build_rows(lines):
    """Business line blocks in title order, then the block «Усього» over all lines."""
    rows, everything = [], []
    for business_line, line in lines.items():
        rows.append({"row_label": line["title"], "indent": 0, "business_line": business_line, "is_line_row": 1, "bold": 1})
        rows += [dict(r, business_line=business_line) for r in build_block(line["items"], indent=1)]
        everything += line["items"]
    # items of the same article from different lines merge into one row in the grand total
    merged = {}
    for i in everything:
        key = (i["group"], i["item"])
        if key in merged:
            merged[key] = dict(merged[key], amount=flt(merged[key]["amount"] + i["amount"], AMOUNT_PRECISION))
        else:
            merged[key] = i
    rows.append({"row_label": _("Усього"), "indent": 0, "is_line_row": 1, "bold": 1})
    rows += build_block(list(merged.values()), indent=1)
    return rows
