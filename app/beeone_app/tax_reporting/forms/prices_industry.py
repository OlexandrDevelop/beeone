# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""1-ціни (пром) «Звіт про ціни виробників промислової продукції» (місячна, Держстат; 1С: РегламентированныйОтчетЦеныПром).

The own production sold in the month (the items replenished by production) — the unit, the average selling price
without VAT of the month and of the previous month and the index; the rows of the table «Ціни», one an item.
"""

import frappe
from frappe.utils import add_months, flt, get_last_day, getdate

from beeone_app.tax_reporting.forms import common as c


def _prices(organization, d1, d2, items):
    if not items:
        return {}
    return {r[0]: (flt(r[1]) / flt(r[2]) if flt(r[2]) else 0) for r in frappe.db.sql(
        """select item, sum(amount), sum(qty) from `tabSales Register` where organization = %s
           and posting_date between %s and %s and item in %s group by item having sum(qty) > 0""",
        (organization, d1, d2, tuple(items)))}


def rows(organization, date_from, date_to):
    d1, d2 = getdate(date_from), getdate(date_to)
    items = frappe.get_all("Item", filters={"replenishment_method": "production", "is_group": 0}, pluck="name") \
        if frappe.get_meta("Item").has_field("replenishment_method") else []
    now = _prices(organization, d1, d2, items)
    p1 = add_months(d1, -1)
    before = _prices(organization, p1, get_last_day(p1), list(now))
    out = []
    for n, item in enumerate(sorted(now, key=lambda i: frappe.db.get_value("Item", i, "item_name") or i), 1):
        values = frappe.db.get_value("Item", item, ["item_name", "stock_uom"], as_dict=True)
        prev = before.get(item)
        out.append({"row_no": n, "product": values.item_name, "uom": values.stock_uom, "price": round(now[item], 2),
                    "price_previous": round(prev, 2) if prev else None,
                    "index": round(now[item] / prev * 100, 1) if prev else None})
    return out


def execute(filters=None):
    f = frappe._dict(filters or {})
    table = rows(f.organization, f.date_from, f.date_to)
    return c.COLUMNS, [c.line("1", "Кількість видів продукції", len(table))] + table


def run_controls(filters):
    f = frappe._dict(filters or {})
    table = rows(f.organization, f.date_from, f.date_to)
    return [c.check("ЦП-1", "У місяці продано власну продукцію", bool(table),
                    "Немає продажів номенклатури зі способом поповнення «Виробництво»", warning=True)]
