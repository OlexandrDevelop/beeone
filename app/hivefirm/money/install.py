# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Installation of predefined money data."""

import frappe

from hivefirm.money.data.cash_flow_items import CONSTANTS, PREDEFINED


def create_cash_flow_items():
    """Create missing predefined Cash Flow Items (idempotent) and fill empty constants."""
    if not frappe.db.table_exists("Cash Flow Item"):
        return

    for predefined_id, title, direction, activity in PREDEFINED:
        if frappe.db.exists("Cash Flow Item", {"predefined_id": predefined_id}):
            continue
        doc = frappe.get_doc({
            "doctype": "Cash Flow Item",
            "title": title,
            "is_group": 0,
            "direction": direction,
            "cash_flow_activity": activity,
            "predefined_id": predefined_id,
        })
        doc.flags.ignore_permissions = True
        doc.insert()

    if not frappe.db.exists("DocType", "HiveFirm Settings"):
        return
    meta = frappe.get_meta("HiveFirm Settings")
    for field, predefined_id in CONSTANTS.items():
        if not meta.has_field(field):
            continue
        if frappe.db.get_single_value("HiveFirm Settings", field):
            continue
        name = frappe.db.get_value("Cash Flow Item", {"predefined_id": predefined_id}, "name")
        frappe.db.set_single_value("HiveFirm Settings", field, name)
