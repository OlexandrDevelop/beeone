# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Budget: periods of the lines (А1) and totals (docs/бюджетування/бюджет.md, «Підсумки документа»)."""

import frappe
from frappe import _
from frappe.utils import flt, formatdate, getdate

from beeone_app.budgeting.doctype.budget.budget_movements import plan_period, row_direction

INCOME = ("income", "receipt")
EXPENSE = ("expense", "payment")


def check_periods(doc):
    """Every `period` is a step of the scenario periodicity inside [period_from, period_to]."""
    periodicity = frappe.db.get_value("Planning Scenario", doc.get("scenario"), "periodicity")
    if not periodicity:
        return
    start, end = doc.get("period_from"), doc.get("period_to")
    for number, row in enumerate(doc.get("lines") or [], start=1):
        if not row.get("period"):
            continue
        day = getdate(row.period)
        # the interval is taken by steps: a quarterly plan from 01.05 reaches the quarter that starts on 01.04
        outside = (start and day < plan_period(start, periodicity)) or (end and day > getdate(end))
        if plan_period(day, periodicity) != day or outside:
            frappe.throw(
                _("Період {0} (рядок {1}) не відповідає періодичності сценарію або виходить за плановий інтервал").format(
                    formatdate(day), number
                )
            )


def calculate_totals(doc):
    """`total_in` / `total_out` / `total_net`; a balance budget has no totals."""
    total_in = total_out = 0.0
    if doc.get("budget_kind") != "balance":
        for row in doc.get("lines") or []:
            direction = row_direction(doc, row)
            if direction in INCOME:
                total_in += flt(row.amount)
            elif direction in EXPENSE:
                total_out += flt(row.amount)
    doc.total_in = flt(total_in, 2)
    doc.total_out = flt(total_out, 2)
    doc.total_net = flt(total_in - total_out, 2)
