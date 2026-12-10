"""Widget «Прострочені платежі» of the manager desktop (T-2779): the overdue stages of the payment schedules today.

Source: docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md (А7, А9) — the stages of «Payment Calendar» with the
payments spread FIFO (schedule_state); the amounts stay in their currencies (totals by currency). The click opens the
report «Графік платежів» with «Лише прострочені».
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.desk_widgets import common

REGISTER = "Payment Calendar"
REPORT = "Payment Schedule Report"
TOP = 8
DIRECTIONS = {"customers": "receipt", "suppliers": "payment"}
OPTION_DIRECTION = {
    "name": "direction",
    "label": "Direction",
    "choices": [["customers", "Customers"], ["suppliers", "Suppliers"]],
    "empty": "All directions",
}


def option_direction() -> dict:
    return {**OPTION_DIRECTION, "label": _(OPTION_DIRECTION["label"]), "empty": _(OPTION_DIRECTION["empty"]),
            "choices": [[value, _(label)] for value, label in OPTION_DIRECTION["choices"]]}


def overdue_payments(options: dict) -> dict:
    from beeone_app.settlements import schedule_reports, schedule_state

    frappe.has_permission(REGISTER, "read", throw=True)
    today = common.today()
    report_filters = frappe._dict(organization=options.get("organization") or None)
    filters = schedule_reports.state_filters(report_filters)
    direction = DIRECTIONS.get(options.get("direction") or "")
    if direction:
        filters["direction"] = direction
    rows = [row for row in schedule_state.stages(filters, today) if row["overdue"] > 0]
    if not rows:
        return {"empty": 1}
    totals = {}
    for row in rows:
        entry = totals.setdefault(row["currency"], {"currency": row["currency"], "amount": 0.0, "count": 0})
        entry["amount"] = flt(entry["amount"] + row["overdue"], 2)
        entry["count"] += 1
    top = sorted(rows, key=lambda r: (-r["overdue_days"], -r["overdue"]))[:TOP]
    names = common.titles("Counterparty", [r["counterparty"] for r in top], field="counterparty_name")
    items = [
        {
            "counterparty_label": names.get(r["counterparty"]) or _("No counterparty"),
            "document_label": f"{_(r['planning_document_type'])} {r['planning_document']}",
            "date": str(r["payment_date"]),
            "days": r["overdue_days"],
            "amount": flt(r["overdue"], 2),
            "currency": r["currency"],
            "direction": r["direction"],
        }
        for r in top
    ]
    report = {"as_of_date": today, "only_overdue": 1, "only_open": 1}
    if options.get("organization"):
        report["organization"] = options["organization"]
    if direction:
        report["direction"] = "Customers" if direction == "receipt" else "Suppliers"
    return {
        "totals": sorted(totals.values(), key=lambda t: t["currency"] or ""),
        "items": items,
        "count": len(rows),
        "open": common.report_link(REPORT, report),
    }
