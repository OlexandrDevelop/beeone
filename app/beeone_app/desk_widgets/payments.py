"""Widget «План платежів» of the manager desktop: the forecast of the cash for 7 days, the planned payments, the expected
receipts, the cash gap and the calendar of the payments by day.

Source: the register «Платіжний календар» (Payment Calendar) read by the report «Платіжний календар» itself
(payment_calendar_report: the rest of the plan, the overdue rest on the first day, the cash at the start) — the forecast
of a day is the «Кінцевий залишок» of the report by day from today. The register has no business line: the widget is
filtered by the organization only.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import add_days, flt

from beeone_app.desk_widgets import common

REGISTER = "Payment Calendar"
REPORT = "Payment Calendar Report"
DAYS = 7
CALENDAR_ROWS = 12


def _report():
    from beeone_app.money.report.payment_calendar_report import payment_calendar_report

    return payment_calendar_report


def payment_plan(options: dict) -> dict:
    report = _report()
    report._check_access()
    frappe.has_permission(REGISTER, "read", throw=True)
    today = common.today()
    days = int(options.get("days") or DAYS)  # the widget shows 7 days, the mobile screen «Гроші» 30 (T-2791)
    end = add_days(today, days - 1)
    filters = frappe._dict(period_from=str(today), period_to=str(end), organization=options.get("organization") or None,
                           periodicity="day", include_overdue=1)
    organizations = report._allowed_organizations(filters)
    periods = report._periods(filters)
    receipts, payments = [0.0] * days, [0.0] * days
    rests = {}  # (date, document, counterparty) of a payment -> [rest, overdue]
    for row in report._plan_rows(filters, organizations):
        if row["amount"] < 0:
            continue  # an overpayment never moves the forecast (as the report)
        found = report._bucket(row, periods, today, today, 1)
        if not found:
            continue
        index, overdue = found
        (receipts if row.get("direction") == "receipt" else payments)[index] += row["amount"]
        if row.get("direction") == "payment":
            key = (periods[index]["from"], row.get("planning_document_type"), row.get("planning_document"), row.get("counterparty"))
            entry = rests.setdefault(key, [0.0, 0])
            entry[0] += row["amount"]
            entry[1] = entry[1] or int(overdue)
    opening = report._opening_balance(filters, organizations)
    balance, forecast = opening, []
    for index in range(days):
        balance += receipts[index] - payments[index]
        forecast.append(flt(balance, 2))
    days = [str(p["from"]) for p in periods]
    out = {
        "days": days,
        "opening": flt(opening, 2),
        "forecast": forecast,
        "planned": flt(sum(payments), 2),
        "receipts": flt(sum(receipts), 2),
        "gap": flt(max(0.0, -min(forecast)), 2),
        "first_gap": _first_gap(organizations),
        "calendar": _calendar(options, rests, today, end),
        "currency": common.currency(),
        "open": common.report_link(REPORT, {"period_from": today, "period_to": end, "periodicity": "day",
                                            "organization": options.get("organization")}),
    }
    if not any(receipts) and not any(payments) and not out["calendar"] and not opening:
        out["empty"] = 1
    return out


GAP_HORIZON_DAYS = 30


def _first_gap(organizations) -> dict | None:
    """The first cash gap of the next 30 days of the forecast with the automatic sources (T-2789): the date, the depth
    and the sum that is missing; None when there is no gap."""
    from beeone_app.money.cash_forecast import summary

    gap = summary.first_gap(organizations, days=GAP_HORIZON_DAYS)
    if not gap:
        return None
    return {"date": str(gap["date"]), "shortfall": flt(gap["shortfall"], 2), "min_balance": flt(gap["min_balance"], 2),
            "min_date": str(gap["min_date"]), "gaps": gap["gaps"]}


def _calendar(options: dict, rests: dict, today, end) -> list:
    """The payments of the days by day: the rest of the plan (to pay: due today or overdue, else planned) and the plans
    of the days that are paid in full (paid)."""
    filters = [[REGISTER, "movement", "=", "receipt"], [REGISTER, "direction", "=", "payment"],
               [REGISTER, "payment_date", "between", [str(today), str(end)]]]
    if options.get("organization"):
        filters.append([REGISTER, "organization", "=", options["organization"]])
    planned = frappe.get_list(
        REGISTER, filters=filters,
        fields=["payment_date", "planning_document_type", "planning_document", "counterparty", {"SUM": "amount", "as": "amount"}],
        group_by="payment_date, planning_document_type, planning_document, counterparty", limit_page_length=0, order_by=None,
    )
    rows = []
    for key, (rest, overdue) in rests.items():
        day = key[0]
        rows.append({"date": str(day), "doctype": key[1], "document": key[2], "counterparty": key[3], "amount": flt(rest, 2),
                     "status": "due" if overdue or day <= today else "planned", "overdue": overdue})
    for r in planned:
        key = (frappe.utils.getdate(r.payment_date), r.planning_document_type, r.planning_document, r.counterparty)
        if key not in rests and flt(r.amount) > 0:
            rows.append({"date": str(key[0]), "doctype": key[1], "document": key[2], "counterparty": key[3],
                         "amount": flt(r.amount, 2), "status": "paid", "overdue": 0})
    rows.sort(key=lambda r: (r["date"], {"paid": 0, "due": 1, "planned": 2}[r["status"]], -r["amount"]))
    rows = rows[:CALENDAR_ROWS]
    names = common.titles("Counterparty", [r["counterparty"] for r in rows], field="counterparty_name")
    for r in rows:
        r["counterparty_label"] = names.get(r["counterparty"]) or _("No counterparty")
        r["document_label"] = f"{_(r['doctype'])} {r['document']}" if r["doctype"] else (r["document"] or "")
    return rows
