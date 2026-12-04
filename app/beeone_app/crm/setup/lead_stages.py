# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined Lead Stage elements «Новий», «Виграно», «Втрачено» (docs/crm/етапи-воронки.md)."""

import frappe

DOCTYPE = "Lead Stage"

# (title, stage_kind, sort_order, probability, color); the first open stage is «Новий» (`stage_new`)
PREDEFINED = (
    ("Новий", "open", 10, 10.0, "#9e9e9e"),
    ("Виграно", "won", 900, 100.0, "#4caf50"),
    ("Втрачено", "lost", 910, 0.0, "#f44336"),
)


def _next_code():
    numbers = [int(code) for code in frappe.get_all(DOCTYPE, pluck="code") if code and code.isdigit()]
    return str(max(numbers, default=0) + 1).zfill(9)


def ensure_predefined_stages():
    """Create the missing predefined stages; stages that exist are kept as they are.

    `stage_won` / `stage_lost` are found by `stage_kind`, `stage_new` by the title among the open stages.
    """
    for title, kind, sort_order, probability, color in PREDEFINED:
        filters = {"title": title} if kind == "open" else {"stage_kind": kind}
        if frappe.db.exists(DOCTYPE, filters):
            continue
        frappe.get_doc(
            {
                "doctype": DOCTYPE, "code": _next_code(), "title": title, "stage_kind": kind,
                "sort_order": sort_order, "probability": probability, "color": color,
            }
        ).insert(ignore_permissions=True)
