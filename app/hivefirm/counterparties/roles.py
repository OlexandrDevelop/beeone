# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Automatic counterparty roles set by sales/purchase documents (KNT-011)."""

import frappe

ROLE_FLAGS = {"customer": "is_customer", "supplier": "is_supplier"}


def ensure_role(counterparty, role):
    """Switch on the flag of the role if it is not set yet; nothing else changes."""
    field = ROLE_FLAGS.get(role)
    if not field:
        frappe.throw(f"Unknown counterparty role: {role}")
    if frappe.db.get_value("Counterparty", counterparty, field):
        return
    frappe.db.set_value("Counterparty", counterparty, field, 1, update_modified=False)
