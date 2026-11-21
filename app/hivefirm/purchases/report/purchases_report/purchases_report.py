"""ZAK-010 report structure: Purchases Report (1C: Отчет «Закупки»).

Defines the filter and column contract only; the aggregation over the
Purchases Register (grouping, returns, landed cost, currency conversion)
belongs to the behavior tasks.
"""

from copy import deepcopy

FILTERS = [{'fieldname': 'date_from', 'label': 'Period From', 'fieldtype': 'Date', 'reqd': 1},
 {'fieldname': 'date_to', 'label': 'Period To', 'fieldtype': 'Date', 'reqd': 1, 'default': 'Today'},
 {'fieldname': 'organization',
  'label': 'Organization',
  'fieldtype': 'MultiSelectList',
  'options': 'Organization'},
 {'fieldname': 'counterparty',
  'label': 'Supplier',
  'fieldtype': 'MultiSelectList',
  'options': 'Counterparty'},
 {'fieldname': 'item', 'label': 'Item', 'fieldtype': 'MultiSelectList', 'options': 'Item'},
 {'fieldname': 'category',
  'label': 'Item Category',
  'fieldtype': 'Link',
  'options': 'Item Category'},
 {'fieldname': 'warehouse', 'label': 'Warehouse', 'fieldtype': 'Link', 'options': 'Business Unit'},
 {'fieldname': 'responsible', 'label': 'Responsible', 'fieldtype': 'Link', 'options': 'Employee'},
 {'fieldname': 'supplier_order',
  'label': 'Supplier Order',
  'fieldtype': 'Link',
  'options': 'Supplier Order'},
 {'fieldname': 'display_currency',
  'label': 'Display Currency',
  'fieldtype': 'Link',
  'options': 'Currency'},
 {'fieldname': 'show_vat', 'label': 'Show VAT', 'fieldtype': 'Check', 'default': '1'},
 {'fieldname': 'include_landed_cost',
  'label': 'Include Additional Costs',
  'fieldtype': 'Check',
  'default': '1'},
 {'fieldname': 'include_returns', 'label': 'Include Returns', 'fieldtype': 'Check', 'default': '1'}]

COLUMNS = [{'fieldname': 'counterparty',
  'label': 'Supplier',
  'fieldtype': 'Link',
  'width': 200,
  'options': 'Counterparty'},
 {'fieldname': 'item', 'label': 'Item', 'fieldtype': 'Link', 'width': 200, 'options': 'Item'},
 {'fieldname': 'qty', 'label': 'Quantity', 'fieldtype': 'Float', 'width': 110, 'precision': 3},
 {'fieldname': 'amount',
  'label': 'Amount Excl VAT',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'vat_amount',
  'label': 'VAT Amount',
  'fieldtype': 'Currency',
  'width': 120,
  'precision': 2},
 {'fieldname': 'amount_with_vat',
  'label': 'Amount Incl VAT',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'landed_cost',
  'label': 'Additional Costs',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'full_cost',
  'label': 'Full Cost',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'avg_price',
  'label': 'Average Price',
  'fieldtype': 'Currency',
  'width': 120,
  'precision': 2},
 {'fieldname': 'min_price',
  'label': 'Minimum Price',
  'fieldtype': 'Currency',
  'width': 120,
  'precision': 2},
 {'fieldname': 'max_price',
  'label': 'Maximum Price',
  'fieldtype': 'Currency',
  'width': 120,
  'precision': 2},
 {'fieldname': 'share_percent',
  'label': 'Share, %',
  'fieldtype': 'Percent',
  'width': 100,
  'precision': 1}]


import frappe
from frappe.utils import flt, getdate, nowdate


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Purchases report over Purchases Register (docs/закупівлі/звіт-закупівлі.md)."""
    filters = frappe._dict(filters or {})
    columns = get_columns()
    if not (filters.get("date_from") and filters.get("date_to")):
        return columns, []
    start, end = getdate(filters.date_from), getdate(filters.date_to or nowdate())

    conditions = ["posting_date >= %(start)s and posting_date <= %(end)s"]
    values = {"start": start, "end": end}

    if not int(filters.get("include_returns") if filters.get("include_returns") is not None else 1):
        conditions.append("direction != 'expense'")

    for name in ("organization", "warehouse", "responsible", "supplier_order"):
        if filters.get(name):
            val = filters[name]
            if isinstance(val, (list, tuple)):
                conditions.append(f"{name} in %(f_{name})s")
            else:
                conditions.append(f"{name} = %(f_{name})s")
            values[f"f_{name}"] = val

    for name in ("counterparty", "item"):
        if filters.get(name):
            val = filters[name]
            if isinstance(val, (list, tuple)):
                conditions.append(f"{name} in %(f_{name})s")
            else:
                conditions.append(f"{name} = %(f_{name})s")
            values[f"f_{name}"] = val

    if filters.get("category"):
        conditions.append("item in (select name from `tabItem` where category = %(f_category)s)")
        values["f_category"] = filters.category

    field_amount = "amount_currency" if filters.get("display_currency") and filters.display_currency != "UAH" else "amount"

    entries = frappe.db.sql(
        f"""select counterparty, item, direction, qty, {field_amount} as amount, vat_amount, landed_cost, posting_date
            from `tabPurchases Register`
            where {" and ".join(conditions)}""",
        values,
        as_dict=True,
    )

    groups = {}
    prices_by_group = {}

    for e in entries:
        sign = 1 if e.direction == "receipt" else -1
        qty = flt(e.qty) * sign
        amt = flt(e.amount) * sign
        vat = flt(e.vat_amount) * sign
        landed = flt(e.landed_cost) * sign

        key = (e.counterparty, e.item)
        row = groups.setdefault(
            key,
            {
                "counterparty": key[0],
                "item": key[1],
                "qty": 0.0,
                "amount": 0.0,
                "vat_amount": 0.0,
                "amount_with_vat": 0.0,
                "landed_cost": 0.0,
                "full_cost": 0.0,
                "avg_price": 0.0,
                "min_price": 0.0,
                "max_price": 0.0,
                "share_percent": 0.0,
            },
        )
        row["qty"] += qty
        row["amount"] += amt
        row["vat_amount"] += vat
        row["landed_cost"] += landed

        if e.direction == "receipt" and flt(e.qty) > 0:
            unit_price = flt(e.amount) / flt(e.qty)
            prices_by_group.setdefault(key, []).append(unit_price)

    rows = []
    total_amount = sum(r["amount"] for r in groups.values())

    for key, r in groups.items():
        r["qty"] = round(r["qty"], 3)
        r["amount"] = round(r["amount"], 2)
        r["vat_amount"] = round(r["vat_amount"], 2)
        r["amount_with_vat"] = round(r["amount"] + r["vat_amount"], 2)
        r["landed_cost"] = round(r["landed_cost"], 2)
        r["full_cost"] = round(r["amount"] + r["landed_cost"], 2)
        r["avg_price"] = round(r["amount"] / r["qty"], 2) if r["qty"] else 0.0

        p_list = prices_by_group.get(key, [])
        r["min_price"] = round(min(p_list), 2) if p_list else r["avg_price"]
        r["max_price"] = round(max(p_list), 2) if p_list else r["avg_price"]
        r["share_percent"] = round((r["amount"] / total_amount * 100), 1) if total_amount else 0.0
        rows.append(r)

    rows.sort(key=lambda r: (r["counterparty"] or "", r["amount"]), reverse=True)

    if rows:
        total_qty = round(sum(r["qty"] for r in rows), 3)
        tot_amount = round(sum(r["amount"] for r in rows), 2)
        tot_vat = round(sum(r["vat_amount"] for r in rows), 2)
        tot_with_vat = round(tot_amount + tot_vat, 2)
        tot_landed = round(sum(r["landed_cost"] for r in rows), 2)
        tot_full = round(tot_amount + tot_landed, 2)
        tot_avg = round(tot_amount / total_qty, 2) if total_qty else 0.0

        total_row = {
            "counterparty": None,
            "item": None,
            "qty": total_qty,
            "amount": tot_amount,
            "vat_amount": tot_vat,
            "amount_with_vat": tot_with_vat,
            "landed_cost": tot_landed,
            "full_cost": tot_full,
            "avg_price": tot_avg,
            "min_price": 0.0,
            "max_price": 0.0,
            "share_percent": 100.0,
        }
        rows.append(total_row)

    return columns, rows
