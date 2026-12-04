# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Month closing step «Розподіл витрат» (А6): the indirect expenses of the overhead line go to the business lines.

For every item of the kind «Непрямі» with a distribution method the total `T` of the expense on the line `overhead`
(by department) is reversed (`−T`) and accrued to the other lines in proportion to the base of the method; the last
share takes the rounding difference. Without a base the expense stays on the overhead line (warning).
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import get_last_day

from beeone_app.finance.data.business_lines import get_predefined
from beeone_app.finance.month_closing import INCOME_EXPENSE, StepResult, d, money, write_rows


def _month_totals(doc) -> list[dict]:
    """Income and expense of the month by (department, business line, item) with the class of the item."""
    return frappe.db.sql(
        """select ie.department, ie.business_line, ie.income_expense_item as item, item.expense_class,
        sum(ie.income) as income, sum(ie.expense) as expense
        from `tabIncome Expense` ie join `tabIncome Expense Item` item on item.name = ie.income_expense_item
        where ie.organization = %(organization)s and ie.posting_date between %(start)s and %(end)s
        and not (ie.registrar_type = 'Month Closing' and ie.registrar = %(closing)s and item.expense_class = 'indirect')
        group by ie.department, ie.business_line, ie.income_expense_item, item.expense_class""",
        {
            "organization": doc.organization, "start": doc.period_month, "end": get_last_day(doc.period_month),
            "closing": doc.name,
        },
        as_dict=True,
    )


def _base(method, rows, overhead) -> dict:
    """The base of the method per business line (not the overhead line)."""
    base = defaultdict(Decimal)
    for row in rows:
        if row.business_line == overhead:
            continue
        income, expense, kind = d(row.income), d(row.expense), row.expense_class
        if method == "by_revenue":
            base[row.business_line] += income
        elif method == "by_gross_profit":
            base[row.business_line] += income - (expense if kind == "cost_of_goods" else 0)
        elif method == "by_direct_costs":
            base[row.business_line] += expense if kind == "direct" else 0
        elif method == "by_cost_of_goods":
            base[row.business_line] += expense if kind == "cost_of_goods" else 0
    return {line: value for line, value in base.items() if value > 0}


def run_distribution(doc) -> StepResult:
    overhead = get_predefined("overhead")
    rows = _month_totals(doc)
    items = frappe.get_all(
        "Income Expense Item",
        filters={"item_kind": "expense", "expense_class": "indirect", "distribution_method": ["not in", ["none", ""]]},
        fields=["name", "distribution_method"],
    )
    written, messages, distributed = [], [], Decimal(0)
    for item in items:
        departments = sorted({row.department for row in rows if row.item == item.name and row.business_line == overhead and d(row.expense)}, key=str)
        for department in departments:
            total = sum(
                (d(row.expense) for row in rows if row.item == item.name and row.business_line == overhead and row.department == department),
                Decimal(0),
            )
            same_department = [row for row in rows if row.department == department]
            base = _base(item.distribution_method, same_department, overhead)
            if not total or not base:
                if total:
                    messages.append(_("Немає бази для розподілу {0}").format(item.name))
                continue
            sum_base, left, lines = sum(base.values()), d(money(total)), sorted(base, key=str)
            common = {"organization": doc.organization, "department": department, "income_expense_item": item.name, "direction": "expense"}
            written.append({**common, "business_line": overhead, "expense": -money(total)})
            for index, line in enumerate(lines):
                share = left if index == len(lines) - 1 else d(money(total * base[line] / sum_base))
                left -= share
                written.append({**common, "business_line": line, "expense": money(share)})
            distributed += total
    count = write_rows(doc, "distribution", INCOME_EXPENSE, written)
    messages.insert(0, _("Розподілено непрямих витрат: {0}").format(f"{money(distributed):,.2f}"))
    return StepResult("done", messages, count, money(distributed))
