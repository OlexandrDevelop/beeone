# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Automatic counterparty roles set by sales/purchase documents (KNT-011)."""

import frappe

ROLE_FLAGS = {
    "customer": "is_customer",
    "supplier": "is_supplier",
    "consignor": "is_consignor",
    "commission_agent": "is_commission_agent",
}
# Contract kind -> role it switches on, and the kind label for the "cannot unflag" message.
CONTRACT_KIND_ROLES = {"with_consignor": "consignor", "with_commission_agent": "commission_agent"}
CONTRACT_KIND_LABELS = {"with_consignor": "З комітентом", "with_commission_agent": "З комісіонером"}


def ensure_role(counterparty, role):
    """Switch on the flag of the role if it is not set yet; nothing else changes."""
    field = ROLE_FLAGS.get(role)
    if not field:
        frappe.throw(f"Unknown counterparty role: {role}")
    if frappe.db.get_value("Counterparty", counterparty, field):
        return
    frappe.db.set_value("Counterparty", counterparty, field, 1, update_modified=False)
