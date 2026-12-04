"""Profit And Loss (FIN-363): months closed by «Закриття місяця» and the allocation records of the closing.

A month is closed when the organization has a Month Closing of it in the state `closed`; other states
(`in_progress`, ...) count as open — their distribution is estimated (FIN-362).
"""

import frappe
from frappe.utils import get_last_day, getdate

CLOSING_REGISTRAR = "Month Closing"

# The records of the step «Розподіл витрат»: registrar Month Closing, item of the kind «Непрямі».
IS_CLOSING_ALLOCATION = "(ie.registrar_type = 'Month Closing' and item.expense_class = 'indirect')"


def _month_sql() -> str:
    """The first day of the month of `ie.posting_date` as text 'YYYY-MM-01' on both databases."""
    if frappe.db.db_type == "postgres":
        return "to_char(ie.posting_date, 'YYYY-MM-01')"
    return "date_format(ie.posting_date, '%%Y-%%m-01')"


def is_closed(organization, month):
    """True when the organization has a Month Closing in the state `closed` for the month of the date."""
    month = getdate(month).replace(day=1)
    return bool(
        frappe.db.exists(
            "Month Closing",
            {
                "organization": organization,
                "closing_state": "closed",
                "deletion_mark": 0,
                "period_month": ["between", [month, get_last_day(month)]],
            },
        )
    )


def fetch_closing_allocations(filters):
    """Register totals of the closing allocation per (organization, month, business line, item) for closed months only.

    Reversals on the overhead line are negative expenses; accruals on the recipient lines are positive.
    """
    conditions = [
        "ie.posting_date between %(period_from)s and %(period_to)s",
        IS_CLOSING_ALLOCATION,
    ]
    values = {"period_from": filters.get("period_from"), "period_to": filters.get("period_to")}
    for field in ("organization", "business_line", "department"):
        if filters.get(field):
            conditions.append(f"ie.{field} = %({field})s")
            values[field] = filters.get(field)
    if filters.get("income_expense_item"):
        from beeone_app.finance.report.profit_and_loss.profit_and_loss import expand_item_group

        items = expand_item_group(filters.income_expense_item)
        if not items:
            return []
        conditions.append("ie.income_expense_item in %(items)s")
        values["items"] = tuple(items)

    rows = frappe.db.sql(
        f"""
        select ie.organization, {_month_sql()} as month,
            ie.business_line, bl.title as business_line_title, bl.is_overhead,
            ie.income_expense_item as item, item.title as item_title,
            sum(ie.expense) as expense
        from `tabIncome Expense` ie
        join `tabIncome Expense Item` item on item.name = ie.income_expense_item
        join `tabBusiness Line` bl on bl.name = ie.business_line
        where {" and ".join(conditions)}
        group by ie.organization, {_month_sql()}, ie.business_line, bl.title,
            bl.is_overhead, ie.income_expense_item, item.title
        """,
        values,
        as_dict=True,
    )
    closed = {}
    result = []
    for row in rows:
        key = (row.organization, str(row.month))
        if key not in closed:
            closed[key] = is_closed(*key)
        if closed[key]:
            result.append(row)
    return result
