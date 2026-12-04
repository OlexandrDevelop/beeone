# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Widgets «Продажі», «Динаміка продажів», «Замовлення покупців» of the Manager Dashboard
(docs/компанія/монітор-керівника.md, "Віджети", "Колонки"): `revenue`, `sales_count`, `avg_check`, `change_percent`,
`open_orders`.

Each `compute(params)` returns the widget card (`title`, `value`, `caption`, `indicators`, `rows`...) or
`{"empty": ...}` when the register has no data; `None` when the user may not read the register. The amounts are in the
accounting currency (the display currency is KOM-181). The registers keep returns and shipments as negative
quantities and amounts, so a plain sum already is "minus returns" / the balance.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.company.dashboard import params as dashboard_params

SALES_REGISTER = "Sales Register"
ORDERS_REGISTER = "Customer Orders Register"
ORDER = "Customer Order"
ORDER_STATE = "Customer Order State"
OPEN_GROUP = "open"
POSITIVE_COLOR = "green"
NEGATIVE_COLOR = "red"
MINUS = "−"
DASH = "—"


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _empty() -> dict:
    return {"empty": _("Немає даних за період")}


def _can_read(register: str) -> bool:
    return bool(frappe.has_permission(register, "read"))


def _caption(start: date, end: date) -> str:
    return _("за період {0} — {1}").format(frappe.utils.formatdate(start), frappe.utils.formatdate(end))


def _period(params: dict) -> str:
    return (params or {}).get("period") or "month"


def _sales_rows(organizations: list[str], start: date, end: date) -> list[dict]:
    """Rows of the register «Продажі» by registrar and day: Σ `amount` (without VAT, returns negative)."""
    return frappe.get_list(
        SALES_REGISTER,
        filters=[
            [SALES_REGISTER, "organization", "in", organizations or [""]],
            [SALES_REGISTER, "posting_date", "between", [start, end]],
        ],
        fields=["registrar_type", "registrar", "posting_date", {"SUM": "amount", "as": "amount"}],
        group_by="registrar_type, registrar, posting_date",
        limit_page_length=0,
    )


def _totals(rows: list[dict]) -> tuple[Decimal, int]:
    """(revenue, number of sales documents); a registrar whose turnover is not positive (a return, the month closing
    that only writes `cost`) is not a sale document."""
    by_registrar: dict[tuple, Decimal] = defaultdict(Decimal)
    for row in rows:
        by_registrar[(row.get("registrar_type"), row.get("registrar"))] += _d(row.get("amount"))
    revenue = sum(by_registrar.values(), Decimal(0))
    return revenue, sum(1 for amount in by_registrar.values() if amount > 0)


def _round(value: Decimal, exp: str = "0.01") -> Decimal:
    return value.quantize(Decimal(exp), rounding=ROUND_HALF_UP)


def format_change(revenue: Decimal, previous: Decimal) -> dict:
    """`change_percent` = (revenue − previous) / previous × 100, «—» at zero previous; format `+0,0 %`."""
    if not previous:
        return {"value": None, "text": DASH, "color": None}
    percent = _round((revenue - previous) / previous * 100, "0.1")
    sign = "+" if percent >= 0 else MINUS
    text = f"{sign}{abs(percent):.1f}".replace(".", ",") + " %"
    return {"value": percent, "text": text, "color": POSITIVE_COLOR if percent >= 0 else NEGATIVE_COLOR}


def compute_sales(params: dict) -> dict | None:
    """`revenue`, `sales_count`, `avg_check` for the period; `change_percent` to the previous one if `compare_previous`."""
    if not _can_read(SALES_REGISTER):
        return None
    period = _period(params)
    today = dashboard_params.current_date()
    start, end = dashboard_params.period_range(period, today)
    organizations = dashboard_params.resolve_organizations(params)
    rows = _sales_rows(organizations, start, end)
    if not rows:
        return _empty()
    revenue, count = _totals(rows)
    avg_check = _round(revenue / count) if count else Decimal(0)
    indicators = {"revenue": revenue, "sales_count": count, "avg_check": avg_check}
    card = {
        "id": "sales",
        "title": _("Продажі"),
        "value": revenue,
        "caption": _caption(start, end),
        "indicators": indicators,
        "revenue": revenue,
        "sales_count": count,
        "avg_check": avg_check,
    }
    if (params or {}).get("compare_previous"):
        prev_start, prev_end = dashboard_params.previous_range(period, today)
        previous, _count = _totals(_sales_rows(organizations, prev_start, prev_end))
        change = format_change(revenue, previous)
        indicators["change_percent"] = change["value"]
        card["change_percent"] = change["text"]
        card["change_color"] = change["color"]
        card["revenue_prev"] = previous
    return card


def trend_buckets(period: str, start: date, end: date) -> list[tuple[date, date, str]]:
    """Bars of the trend: one for a day, days for a week/month, weeks for a quarter, months for a year."""
    buckets: list[tuple[date, date, str]] = []
    if period in ("day", "week", "month"):
        day = start
        while day <= end:
            buckets.append((day, day, frappe.utils.formatdate(day)))
            day += timedelta(days=1)
    elif period == "quarter":
        first = start
        while first <= end:
            last = min(first + timedelta(days=6 - first.weekday()), end)
            buckets.append((first, last, f"{frappe.utils.formatdate(first)} — {frappe.utils.formatdate(last)}"))
            first = last + timedelta(days=1)
    else:
        first = start
        while first <= end:
            last = min(date(first.year + (first.month == 12), first.month % 12 + 1, 1) - timedelta(days=1), end)
            buckets.append((first, last, f"{first.year}-{first.month:02d}"))
            first = last + timedelta(days=1)
    return buckets


def compute_sales_trend(params: dict) -> dict | None:
    """Revenue bars of the period; the buckets without sales are 0."""
    if not _can_read(SALES_REGISTER):
        return None
    period = _period(params)
    start, end = dashboard_params.period_range(period, dashboard_params.current_date())
    rows = _sales_rows(dashboard_params.resolve_organizations(params), start, end)
    if not rows:
        return _empty()
    by_day: dict[date, Decimal] = defaultdict(Decimal)
    for row in rows:
        by_day[getdate(row["posting_date"])] += _d(row.get("amount"))
    bars = [
        {
            "from": first,
            "to": last,
            "label": label,
            "revenue": sum((amount for day, amount in by_day.items() if first <= day <= last), Decimal(0)),
        }
        for first, last, label in trend_buckets(period, start, end)
    ]
    return {
        "id": "sales_trend",
        "title": _("Динаміка продажів"),
        "value": sum((bar["revenue"] for bar in bars), Decimal(0)),
        "caption": _caption(start, end),
        "indicators": {"revenue": sum((bar["revenue"] for bar in bars), Decimal(0))},
        "rows": bars,
    }


def _open_order_rows(organizations: list[str], today: date) -> list[dict]:
    """Orders of the state group «Відкрите» with a positive balance of the register «Замовлення покупців»."""
    balances = frappe.get_list(
        ORDERS_REGISTER,
        filters=[[ORDERS_REGISTER, "organization", "in", organizations or [""]]],
        fields=["customer_order", {"SUM": "qty", "as": "balance"}],
        group_by="customer_order",
        limit_page_length=0,
    )
    remaining = {row["customer_order"]: _d(row["balance"]) for row in balances if _d(row["balance"]) > 0}
    if not remaining:
        return []
    open_states = frappe.get_all(ORDER_STATE, filters={"state_group": OPEN_GROUP}, pluck="name")
    orders = frappe.get_all(
        ORDER,
        filters={"name": ["in", list(remaining)], "order_state": ["in", open_states or [""]], "docstatus": 1},
        fields=["name", "document_amount", "shipment_date"],
    )
    ordered = defaultdict(Decimal)
    for row in frappe.get_all(
        ORDERS_REGISTER,
        filters={"customer_order": ["in", [o["name"] for o in orders] or [""]], "qty": [">", 0]},
        fields=["customer_order", "qty"],
        limit_page_length=0,
    ):
        ordered[row["customer_order"]] += _d(row["qty"])
    rows = []
    for order in orders:
        left = remaining[order["name"]]
        share = min(left / ordered[order["name"]], Decimal(1)) if ordered[order["name"]] else Decimal(1)
        shipment = getdate(order["shipment_date"]) if order.get("shipment_date") else None
        rows.append(
            {
                "customer_order": order["name"],
                "remaining_qty": left,
                "remaining_amount": _round(_d(order.get("document_amount")) * share),
                "shipment_date": shipment,
                "overdue": bool(shipment and shipment < today),
            }
        )
    return rows


def compute_orders(params: dict) -> dict | None:
    """`open_orders` = number of orders in the state group «Відкрите» with a balance > 0; the balance amount is the
    order amount pro rata to the unshipped quantity; overdue = shipment date before today."""
    if not _can_read(ORDERS_REGISTER):
        return None
    today = dashboard_params.current_date()
    rows = _open_order_rows(dashboard_params.resolve_organizations(params), today)
    if not rows:
        return _empty()
    overdue = [row for row in rows if row["overdue"]]
    total = sum((row["remaining_amount"] for row in rows), Decimal(0))
    return {
        "id": "orders",
        "title": _("Замовлення покупців"),
        "value": len(rows),
        "caption": _("станом на {0}").format(frappe.utils.formatdate(today)),
        "indicators": {"open_orders": len(rows)},
        "open_orders": len(rows),
        "remaining_amount": total,
        "overdue_orders": len(overdue),
        "overdue_amount": sum((row["remaining_amount"] for row in overdue), Decimal(0)),
        "rows": rows,
    }
