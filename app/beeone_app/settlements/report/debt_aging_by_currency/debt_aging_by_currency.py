# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Report «Аналіз заборгованості за строками» (T-2779): the open stages of the payment schedules by the age of the
delay, separately by currency (no conversion).

Source of truth: docs/взаєморозрахунки/звіт-аналіз-заборгованості-за-строками.md.
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.settlements import schedule_reports, schedule_state

BUCKETS = (("not_due", None, 0), ("days_1_30", 1, 30), ("days_31_60", 31, 60), ("days_61_90", 61, 90), ("days_over_90", 91, None))
AMOUNTS = [bucket[0] for bucket in BUCKETS] + ["total"]


def get_columns():
    money = {"fieldtype": "Float", "precision": 2, "width": 120}
    return [
        {"fieldname": "direction", "label": _("Direction"), "fieldtype": "Data", "width": 110},
        {"fieldname": "counterparty", "label": _("Counterparty"), "fieldtype": "Link", "options": "Counterparty", "width": 200},
        {"fieldname": "contract", "label": _("Contract"), "fieldtype": "Link", "options": "Counterparty Contract", "width": 180},
        {"fieldname": "currency", "label": _("Currency"), "fieldtype": "Link", "options": "Currency", "width": 80},
        {"fieldname": "not_due", "label": _("Not Due"), **money},
        {"fieldname": "days_1_30", "label": _("1–30 days"), **money},
        {"fieldname": "days_31_60", "label": _("31–60 days"), **money},
        {"fieldname": "days_61_90", "label": _("61–90 days"), **money},
        {"fieldname": "days_over_90", "label": _("Over 90 days"), **money},
        {"fieldname": "total", "label": _("Total"), **money},
        {"fieldname": "max_overdue_days", "label": _("Max Overdue Days"), "fieldtype": "Int", "width": 110},
    ]


def bucket_of(days: int) -> str:
    for name, low, high in BUCKETS:
        if (low is None or days >= low) and (high is None or days <= high):
            return name
    return BUCKETS[-1][0]


def get_data(filters) -> list[dict]:
    filters = schedule_reports.prepare(filters)
    groups = {}
    for stage in schedule_state.stages(schedule_reports.state_filters(filters), filters.as_of_date):
        if stage["rest"] <= 0:
            continue
        key = (stage["direction"], stage["counterparty"], stage["contract"], stage["currency"])
        row = groups.setdefault(key, {"direction": schedule_reports.direction_label(key[0]), "counterparty": key[1],
                                      "contract": key[2], "currency": key[3], "max_overdue_days": 0,
                                      **{name: 0.0 for name in AMOUNTS}})
        row[bucket_of(stage["overdue_days"])] += stage["rest"]
        row["total"] += stage["rest"]
        row["max_overdue_days"] = max(row["max_overdue_days"], stage["overdue_days"])
    rows = sorted(groups.values(), key=lambda r: (r["currency"] or "", r["direction"], r["counterparty"] or "", r["contract"] or ""))
    totals = {}
    for row in rows:
        for name in AMOUNTS:
            row[name] = flt(row[name], 2)
        total = totals.setdefault(row["currency"], {"counterparty": None, "contract": None, "currency": row["currency"],
                                                     "direction": _("Total {0}").format(row["currency"]), "is_total": 1,
                                                     "max_overdue_days": 0, **{name: 0.0 for name in AMOUNTS}})
        for name in AMOUNTS:
            total[name] = flt(total[name] + row[name], 2)
        total["max_overdue_days"] = max(total["max_overdue_days"], row["max_overdue_days"])
    return rows + [totals[currency] for currency in sorted(totals)]


def execute(filters=None):
    frappe.has_permission("Payment Calendar", "read", throw=True)
    return get_columns(), get_data(filters)
