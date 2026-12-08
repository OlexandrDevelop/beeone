"""Sales widgets of the manager desktop: KPI, the daily dynamics, sales by business line, the gross margin.

Source: the register «Продажі» (Sales Register), as the report «Валовий прибуток» (gross_profit_report.get_data):
the turnover is the revenue without VAT (`amount`), the gross profit is `amount − cost`. The widgets need the right of
the report (`check_access`, «Бачити собівартість»), without it the widget shows the lock.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_last_day

from beeone_app.desk_widgets import common

REGISTER = "Sales Register"
REPORT = "Gross Profit Report"
DYNAMICS_DAYS = 30  # «День»: the last 30 days by day


def _check():
    from beeone_app.sales.report.gross_profit_report import gross_profit_report

    frappe.has_permission(REGISTER, "read", throw=True)
    gross_profit_report.check_access()


def _filters(options: dict, start, end) -> list:
    filters = [[REGISTER, "posting_date", "between", [str(start), str(end)]]]
    for field in ("business_line", "organization"):
        if options.get(field):
            filters.append([REGISTER, field, "=", options[field]])
    return filters


def _sums(options: dict, start, end, group_by=None) -> list:
    fields = [{"SUM": "amount", "as": "amount"}, {"SUM": "cost", "as": "cost"}]
    if group_by:
        fields.insert(0, group_by)
    return frappe.get_list(
        REGISTER, filters=_filters(options, start, end), fields=fields, group_by=group_by, limit_page_length=0,
        order_by=None,  # an aggregate has no default sort (PostgreSQL refuses it)
    )


def totals(options: dict, start, end) -> dict:
    """Revenue, cost, gross profit and margin of the period: the figures of the total row of the report."""
    rows = _sums(options, start, end)
    revenue = flt(rows[0].get("amount") if rows else 0, 2)
    cost = flt(rows[0].get("cost") if rows else 0, 2)
    profit = flt(revenue - cost, 2)
    return {"revenue": revenue, "cost": cost, "gross_profit": profit, "margin": common.percent(profit, revenue)}


def _link(options: dict, start, end) -> dict:
    return common.report_link(REPORT, {"date_from": start, "date_to": end, "business_line": options.get("business_line"),
                                       "organization": options.get("organization")})


def kpi(options: dict) -> dict:
    """«KPI продажів і прибутку»: the turnover and the gross profit of the month and of the day."""
    _check()
    out = {"period": options.get("period") or "month", "currency": common.currency()}
    for period in ("month", "day"):
        start, end = common.period_range(period)
        out[period] = {**totals(options, start, end), "from": str(start), "to": str(end)}
    start, end = common.period_range(out["period"])
    out["open"] = _link(options, start, end)
    if not out["month"]["revenue"] and not out["month"]["cost"] and not out["day"]["revenue"]:
        out["empty"] = 1
    return out


def dynamics(options: dict) -> dict:
    """«Динаміка продажів і прибутку»: the turnover (bars) and the gross profit (line) by day — the days of the month
    («Місяць») or the last 30 days («День»); the average, the largest and the smallest turnover of a day with sales."""
    _check()
    today = common.today()
    if options.get("period") == "day":
        start, end = add_days(today, -(DYNAMICS_DAYS - 1)), today
    else:
        start, end = common.period_range("month")[0], get_last_day(today)
    by_day = {}
    for row in _sums(options, start, min(end, today), "posting_date"):
        by_day[str(row.posting_date)] = (flt(row.amount, 2), flt(flt(row.amount, 2) - flt(row.cost, 2), 2))
    days, revenue, profit = [], [], []
    day = start
    while day <= end:
        key = str(day)
        days.append(key)
        value = by_day.get(key)
        revenue.append(value[0] if value else (0.0 if day <= today else None))
        profit.append(value[1] if value else (0.0 if day <= today else None))
        day = add_days(day, 1)
    sold = [(d, r, p) for d, r, p in zip(days, revenue, profit, strict=True) if r]
    out = {"period": options.get("period") or "month", "days": days, "revenue": revenue, "profit": profit, "currency": common.currency(),
           "open": _link(options, start, min(end, today))}
    if not sold:
        out["empty"] = 1
        return out
    top = max(sold, key=lambda x: x[1])
    low = min(sold, key=lambda x: x[1])
    out["stats"] = {
        "days": len(sold),
        "avg_revenue": flt(sum(x[1] for x in sold) / len(sold), 2),
        "avg_profit": flt(sum(x[2] for x in sold) / len(sold), 2),
        "max": {"value": top[1], "date": top[0]},
        "min": {"value": low[1], "date": low[0]},
        "revenue": flt(sum(x[1] for x in sold), 2),
        "profit": flt(sum(x[2] for x in sold), 2),
    }
    return out


def by_business_line(options: dict) -> dict:
    """«Продажі за напрямками»: the turnover of the period by business line (the largest five, the rest «Інші»)."""
    _check()
    start, end = common.period_range(options.get("period") or "month")
    rows = _sums({**options, "business_line": ""}, start, end, "business_line")
    names = common.titles("Business Line", [r.business_line for r in rows])
    parts = [
        {"key": r.business_line or "", "label": names.get(r.business_line) or _(common.NOT_SET), "value": flt(r.amount, 2)}
        for r in rows
        if flt(r.amount, 2)
    ]
    total = flt(sum(p["value"] for p in parts), 2)
    parts = common.top_parts(parts)
    for part in parts:
        part["share"] = common.percent(part["value"], total)
    out = {"period": options.get("period") or "month", "total": total, "parts": parts, "currency": common.currency(),
           "open": _link({**options, "business_line": ""}, start, end)}
    if not parts:
        out["empty"] = 1
    return out


def margin(options: dict) -> dict:
    """«Валова маржа, %»: gross profit / revenue × 100 of the period (the «Маржа, %» of the total row of the report)."""
    _check()
    start, end = common.period_range(options.get("period") or "month")
    out = {"period": options.get("period") or "month", **totals(options, start, end), "open": _link(options, start, end)}
    if out["margin"] is None:
        out["empty"] = 1
    return out
