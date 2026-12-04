# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ф6 «Інформація за сегментами» — the appendix to the notes of the annual statements (П(С)БО 29, додаток 1).

A segment is a «Напрям діяльності» (Business Line, not an overhead one) of the accounting. The entries of the ledger
have no analytics of the business line, the register «Доходи і витрати» (Income Expense) has it — written by the same
documents: the revenue of a segment (row 011, «зовнішнім покупцям») is the income of the item «Виручка від
реалізації» (and its subitems), the cost of sales (row 081) the expense of the items of the class «Собівартість», both
without the month closing (registrar «Month Closing»); the result of the segment (row 180) is their difference. The
assets of a segment (row 200, the balances of 28 and 361 by the business line) cannot be counted: 0 with a warning,
they are entered by hand. With no business line in the period the rows of one segment are left to be entered by hand.

The rows of the report: «S.<n>» the name of the segment n (1…6, the columns 3–14 of the form by two), «<row>.<n>» its
values for the year in thousands; a row changed by hand stays on the refill (fill._merge).
"""

import frappe
from frappe.utils import flt, getdate

from beeone_app.tax_reporting.forms import common as c

SECTION = "Ф6"  # view.SECTION_TITLES
MAX_SEGMENTS = 6
REVENUE_ITEM = "sales_revenue"
COST_CLASS = "cost_of_goods"
CLOSING = "Month Closing"
# the rows of a segment the report keeps: (row, title); 010/040 = 011, 080/140 = 081, 070/170/190 of the form follow
ROWS = [("011", "Доходи від реалізації продукції (товарів, робіт, послуг) зовнішнім покупцям"),
        ("081", "Собівартість реалізованої продукції (товарів, робіт, послуг) зовнішнім покупцям"),
        ("180", "Фінансовий результат діяльності сегмента"),
        ("200", "Активи звітних сегментів")]
MANUAL = "Показники введено вручну"
ASSETS = "Активи сегментів не розраховуються"


def _items(predefined_id=None, expense_class=None):
    """The items (with their subitems) of the predefined item or of the expense class."""
    filters = {"predefined_id": predefined_id} if predefined_id else {"expense_class": expense_class}
    found = set(frappe.get_all("Income Expense Item", filters=filters, pluck="name"))
    more = found
    while more:
        more = set(frappe.get_all("Income Expense Item", filters={"parent_item": ["in", list(more)]}, pluck="name")) - found
        found |= more
    return found


def segments(organization, date_from, date_to):
    """[{business_line, title, revenue, cost}] in hryvnias, the largest revenue first."""
    revenue, cost = _items(predefined_id=REVENUE_ITEM), _items(expense_class=COST_CLASS)
    if not (revenue or cost):
        return []
    rows = frappe.db.sql(
        """select ie.business_line, bl.title,
                  sum(case when ie.income_expense_item in %(revenue)s then ie.income else 0 end) as revenue,
                  sum(case when ie.income_expense_item in %(cost)s then ie.expense else 0 end) as cost
           from `tabIncome Expense` ie join `tabBusiness Line` bl on bl.name = ie.business_line
           where ie.organization = %(org)s and ie.posting_date between %(d1)s and %(d2)s
             and coalesce(ie.registrar_type, '') != %(closing)s and coalesce(bl.is_overhead, 0) = 0
             and ie.income_expense_item in %(items)s
           group by ie.business_line, bl.title""",
        {"org": organization, "d1": getdate(date_from), "d2": getdate(date_to), "closing": CLOSING,
         "revenue": tuple(revenue) or ("",), "cost": tuple(cost) or ("",), "items": tuple(revenue | cost)},
        as_dict=True)
    out = [frappe._dict(business_line=r.business_line, title=r.title, revenue=flt(r.revenue), cost=flt(r.cost))
           for r in rows if flt(r.revenue) or flt(r.cost)]
    return sorted(out, key=lambda r: (-r.revenue, r.title or ""))


def values(organization, date_from, date_to):
    """[(name, {row: thousands})] of the segments the form takes (at most six)."""
    out = []
    for s in segments(organization, date_from, date_to)[:MAX_SEGMENTS]:
        revenue, cost = c.thousands(s.revenue), c.thousands(s.cost)
        out.append((s.title, {"011": revenue, "081": cost, "180": revenue - cost, "200": 0}))
    return out


def execute(filters=None):
    f = frappe._dict(filters or {})
    found = values(f.organization, f.date_from, f.date_to) or [("", {code: 0 for code, _t in ROWS})]
    data = []
    for n, (name, rows) in enumerate(found, 1):
        data.append(c.line(f"S.{n}", f"Сегмент {n}: найменування", name or None, SECTION))
        data += [c.line(f"{code}.{n}", f"Сегмент {n}: {title}", rows[code], SECTION) for code, title in ROWS]
    return c.COLUMNS, data


def run_controls(filters):
    f = frappe._dict(filters or {})
    found = segments(f.organization, f.date_from, f.date_to)
    out = [c.check("Ф6-1", ASSETS, False, "У проводках немає аналітики напряму діяльності: активи сегментів "
                   "(рядок 200) вводяться вручну", warning=True)]
    if not found:
        out.append(c.check("Ф6-2", MANUAL, False, "За період немає доходів і собівартості за напрямами діяльності: "
                           "введіть найменування і показники сегментів", warning=True))
    elif len(found) > MAX_SEGMENTS:
        out.append(c.check("Ф6-3", f"Сегментів не більше {MAX_SEGMENTS}", False,
                           f"Напрямів діяльності {len(found)}: у форму взято {MAX_SEGMENTS} з найбільшим доходом",
                           warning=True))
    else:
        out.append(c.check("Ф6-2", "Сегменти — напрями діяльності обліку", True))
    return out
