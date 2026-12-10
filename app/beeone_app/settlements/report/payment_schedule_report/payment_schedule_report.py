# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Report «Графік платежів» (T-2779): the stages of the payment schedules of the customer and supplier documents.

Source of truth: docs/взаєморозрахунки/звіт-графік-платежів.md; the state of a stage — schedule_state (А7 of
docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md). A row is a stage; the document is a link (drill-down).
"""

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.settlements import schedule_reports, schedule_state


def get_columns():
    return [
        {"fieldname": "direction", "label": _("Direction"), "fieldtype": "Data", "width": 110},
        {"fieldname": "counterparty", "label": _("Counterparty"), "fieldtype": "Link", "options": "Counterparty", "width": 200},
        {"fieldname": "contract", "label": _("Contract"), "fieldtype": "Link", "options": "Counterparty Contract", "width": 180},
        {"fieldname": "planning_document_type", "label": _("Document Type"), "fieldtype": "Link", "options": "DocType", "width": 150},
        {"fieldname": "planning_document", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "planning_document_type", "width": 160},
        {"fieldname": "payment_date", "label": _("Payment Date"), "fieldtype": "Date", "width": 100},
        {"fieldname": "currency", "label": _("Currency"), "fieldtype": "Link", "options": "Currency", "width": 80},
        {"fieldname": "plan", "label": _("Plan"), "fieldtype": "Float", "precision": 2, "width": 120},
        {"fieldname": "paid", "label": _("Paid"), "fieldtype": "Float", "precision": 2, "width": 120},
        {"fieldname": "rest", "label": _("Rest"), "fieldtype": "Float", "precision": 2, "width": 120},
        {"fieldname": "overdue", "label": _("Overdue"), "fieldtype": "Float", "precision": 2, "width": 120},
        {"fieldname": "overdue_days", "label": _("Overdue Days"), "fieldtype": "Int", "width": 100},
    ]


def get_data(filters) -> list[dict]:
    filters = schedule_reports.prepare(filters)
    rows = []
    for stage in schedule_state.stages(schedule_reports.state_filters(filters), filters.as_of_date):
        if filters.get("payments_from") and stage["payment_date"] < getdate(filters.payments_from):
            continue
        if filters.get("payments_to") and stage["payment_date"] > getdate(filters.payments_to):
            continue
        if int(filters.get("only_open") or 0) and stage["rest"] <= 0:
            continue
        if int(filters.get("only_overdue") or 0) and not stage["overdue"]:
            continue
        rows.append({**stage, "direction": schedule_reports.direction_label(stage["direction"])})
    return rows


def execute(filters=None):
    frappe.has_permission("Payment Calendar", "read", throw=True)
    return get_columns(), get_data(filters)
