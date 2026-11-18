"""Profit And Loss, source «Доходи і витрати» (FIN-361): register totals by business line, item and result group."""

import frappe
from frappe.utils import flt

from hivefirm.finance.enums import result_group_of

AMOUNT_PRECISION = 2


def fetch_register_totals(filters):
    """Σ income / expense of the Income Expense register per (business line, item) for the period and filters."""
    from hivefirm.finance.report.profit_and_loss.profit_and_loss import expand_item_group

    conditions = ["ie.posting_date between %(period_from)s and %(period_to)s"]
    values = {"period_from": filters.get("period_from"), "period_to": filters.get("period_to")}
    for field in ("organization", "business_line", "department"):
        if filters.get(field):
            conditions.append(f"ie.{field} = %({field})s")
            values[field] = filters.get(field)
    if filters.get("income_expense_item"):
        items = expand_item_group(filters.income_expense_item)
        if not items:
            return []
        conditions.append("ie.income_expense_item in %(items)s")
        values["items"] = tuple(items)

    return frappe.db.sql(
        f"""
        select ie.business_line, bl.title as business_line_title,
            ie.income_expense_item as item, item.title as item_title, item.code as item_code,
            item.item_kind, item.expense_class, item.predefined_id,
            sum(ie.income) as income, sum(ie.expense) as expense
        from `tabIncome Expense` ie
        join `tabIncome Expense Item` item on item.name = ie.income_expense_item
        left join `tabBusiness Line` bl on bl.name = ie.business_line
        where {" and ".join(conditions)}
        group by ie.business_line, bl.title, ie.income_expense_item, item.title, item.code,
            item.item_kind, item.expense_class, item.predefined_id
        order by bl.title, item.code
        """,
        values,
        as_dict=True,
    )


def classify(record):
    """Result group, signed result (+income / −expense) and amount shown for a register total.

    Expenses are shown positive; with allocate_indirect = 0 an indirect expense stays a direct one (FIN-010).
    """
    group = result_group_of(record.item_kind, record.expense_class, record.predefined_id)
    if record.item_kind == "income":
        amount = flt(record.income, AMOUNT_PRECISION)
        sign = 1
    else:
        amount = flt(record.expense, AMOUNT_PRECISION)
        sign = -1
    return group, sign, amount


def calculate(filters):
    """{business_line: {"title", "items": [{group, sign, amount, item, item_title}]}} ordered by title."""
    lines = {}
    for record in fetch_register_totals(filters):
        group, sign, amount = classify(record)
        line = lines.setdefault(
            record.business_line, {"title": record.business_line_title or record.business_line, "items": []}
        )
        line["items"].append(
            {"group": group, "sign": sign, "amount": amount, "item": record.item, "item_title": record.item_title}
        )
    return lines
