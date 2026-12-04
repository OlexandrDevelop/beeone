# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined Customer Order State elements (PRD-150)."""

import frappe

DOCTYPE = "Customer Order State"

PREDEFINED = (
    {"predefined_id": "state_open", "title": "Відкрите", "state_group": "open", "color": "#9e9e9e", "sort_order": 10},
    {"predefined_id": "state_in_progress", "title": "В роботі", "state_group": "in_progress", "color": "#2196f3", "sort_order": 20},
    {"predefined_id": "state_completed", "title": "Завершене", "state_group": "completed", "color": "#4caf50", "sort_order": 30},
    {"predefined_id": "state_canceled", "title": "Скасоване", "state_group": "canceled", "color": "#f44336", "sort_order": 40},
)


def _next_code():
    """Next free 9-character numeric code."""
    codes = frappe.get_all(DOCTYPE, pluck="code")
    numbers = [int(code) for code in codes if code and code.isdigit()]
    return str(max(numbers, default=0) + 1).zfill(9)


def ensure_predefined_states():
    """Create the missing predefined states; existing ones are never overwritten."""
    for item in PREDEFINED:
        if frappe.db.exists(DOCTYPE, {"predefined_id": item["predefined_id"]}):
            continue
        # A legacy row with the same title becomes the predefined element.
        legacy = frappe.db.get_value(
            DOCTYPE,
            {"title": item["title"], "state_group": item["state_group"], "predefined_id": ["is", "not set"]},
            "name",
        )
        if legacy:
            frappe.db.set_value(DOCTYPE, legacy, "predefined_id", item["predefined_id"])
            continue
        frappe.get_doc({"doctype": DOCTYPE, "code": _next_code(), **item}).insert(ignore_permissions=True)


def predefined(predefined_id):
    """Name of the element with the given predefined id."""
    return frappe.db.get_value(DOCTYPE, {"predefined_id": predefined_id}, "name")


def first_open_state():
    """First not-marked state of group `open` by sort_order."""
    return frappe.db.get_value(
        DOCTYPE,
        {"state_group": "open", "deletion_mark": 0},
        "name",
        order_by="sort_order asc, name asc",
    )
