# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Predefined Supplier Order State elements (docs/закупівлі/стани-замовлень-постачальникам.md, T-2731).

A new site had none, and the settings could not be saved without `new_supplier_order_state`. They are created only in an
empty catalog: a site that already has its own states (the 1C migration makes «Новий», «В роботі»…) keeps them.
"""

import frappe

DOCTYPE = "Supplier Order State"

PREDEFINED = (
    {"predefined_id": "state_open", "title": "Відкрите", "state_group": "open", "color": "#9e9e9e", "sort_order": 10},
    {"predefined_id": "state_in_progress", "title": "В роботі", "state_group": "in_progress", "color": "#2196f3", "sort_order": 20},
    {"predefined_id": "state_completed", "title": "Завершене", "state_group": "completed", "color": "#4caf50", "sort_order": 30},
    {"predefined_id": "state_canceled", "title": "Скасоване", "state_group": "canceled", "color": "#f44336", "sort_order": 40},
)


def ensure_predefined_states():
    """Create the predefined states in an empty catalog; idempotent."""
    if not frappe.db.table_exists(DOCTYPE) or frappe.db.count(DOCTYPE):
        return
    for code, item in enumerate(PREDEFINED, 1):
        frappe.get_doc({"doctype": DOCTYPE, "code": str(code).zfill(9), **item}).insert(ignore_permissions=True)
