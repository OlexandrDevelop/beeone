"""Dossier section «Продажі» (KNT-058): turnovers of the Sales Register by period and the ten largest items.

Amounts are without VAT in the accounting currency; returns are negative in the register and reduce the sums.
"""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe.utils import getdate

from beeone_app.counterparties import dossier
from beeone_app.counterparties.dossier_sections._common import column, title

SECTION_ID = "sales"
REGISTER = "Sales Register"
GROUPING_KEY = "sales_grouping"
ZERO = Decimal(0)


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value) -> float:
    return float(round(value, 2))


def register_filters(register, filters):
    """Register rows of the counterparty inside date_from…date_to (the registers hold posted documents only)."""
    conditions = [[register, "counterparty", "=", filters.get("counterparty")]]
    if filters.get("date_from"):
        conditions.append([register, "posting_date", ">=", getdate(filters["date_from"])])
    if filters.get("date_to"):
        conditions.append([register, "posting_date", "<=", getdate(filters["date_to"])])
    for field in ("organization", "contract"):
        if filters.get(field):
            conditions.append([register, field, "=", filters[field]])
    return conditions


def turnovers_by_period(register, filters, grouping, fields):
    """{period: {field: Decimal}} summed from the daily turnovers of the register."""
    rows = frappe.get_list(
        register,
        filters=register_filters(register, filters),
        fields=["posting_date", *({"SUM": f, "as": f} for f in fields)],
        group_by="posting_date",
        limit_page_length=0,
    )
    result = defaultdict(lambda: {f: ZERO for f in fields})
    for row in rows:
        bucket = result[dossier.period_label(row.get("posting_date"), grouping)]
        for field in fields:
            bucket[field] += _d(row.get(field))
    return result


def top_items(register, filters, prefix):
    """Subtable «Найбільші позиції»: the ten items with the largest amount, descending."""
    rows = frappe.get_list(
        register,
        filters=register_filters(register, filters),
        fields=["item", {"SUM": "qty", "as": "qty"}, {"SUM": "amount", "as": "amount"}],
        group_by="item",
        limit_page_length=0,
    )
    rows = sorted(rows, key=lambda r: _d(r.get("amount")), reverse=True)[: dossier.TOP_ITEMS]
    items = [
        {
            f"{prefix}_item": r.get("item"),
            f"{prefix}_item_title": title("Item", r.get("item")),
            f"{prefix}_qty": float(round(_d(r.get("qty")), 3)),
            f"{prefix}_item_amount": _money(_d(r.get("amount"))),
        }
        for r in rows
    ]
    amount_field = f"{prefix}_item_amount"
    return {
        "id": f"{prefix}_top_items",
        "title": "Найбільші позиції",
        "columns": [
            column(f"{prefix}_item", "Номенклатура", "Link"),
            column(f"{prefix}_qty", "Кількість", "Float"),  # no total: the units of different items differ
            column(amount_field, "Сума", "Currency", total="sum"),
        ],
        "rows": items,
        "totals": {amount_field: _money(sum((_d(i[amount_field]) for i in items), ZERO))} if items else {},
    }


def _margin(profit, amount):
    return float(round(profit / amount * 100, 1)) if amount else None


def build(filters):
    grouping = dossier.grouping_of(filters, GROUPING_KEY)
    fields = ("amount", "vat_amount", "cost")
    periods = turnovers_by_period(REGISTER, filters, grouping, fields)

    rows = []
    total = {f: ZERO for f in fields}
    for period in sorted(periods):
        values = periods[period]
        profit = values["amount"] - values["cost"]
        rows.append(
            {
                "sa_period": period,
                "sa_amount": _money(values["amount"]),
                "sa_vat": _money(values["vat_amount"]),
                "sa_cost": _money(values["cost"]),
                "sa_profit": _money(profit),
                "sa_margin": _margin(profit, values["amount"]),
            }
        )
        for field in fields:
            total[field] += values[field]

    totals = {}
    if rows:
        profit = total["amount"] - total["cost"]
        totals = {
            "sa_amount": _money(total["amount"]),
            "sa_vat": _money(total["vat_amount"]),
            "sa_cost": _money(total["cost"]),
            "sa_profit": _money(profit),
            "sa_margin": _margin(profit, total["amount"]),  # recalculated from the totals, not averaged
        }

    return {
        "id": SECTION_ID,
        "title": dossier.SECTION_TITLES[SECTION_ID],
        "columns": [
            column("sa_period", "Період"),
            column("sa_amount", "Сума продажів", "Currency", total="sum"),
            column("sa_vat", "ПДВ", "Currency", total="sum"),
            column("sa_cost", "Собівартість", "Currency", total="sum"),
            column("sa_profit", "Валовий прибуток", "Currency", total="sum"),
            column("sa_margin", "Рентабельність, %", "Float"),
        ],
        "rows": rows,
        "totals": totals,
        "grouping": grouping,
        "subtable": top_items(REGISTER, filters, "sa"),
    }


dossier.SECTION_BUILDERS[SECTION_ID] = build
