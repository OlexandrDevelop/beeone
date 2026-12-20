# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Installation of predefined money data."""

import frappe

from beeone_app.money.data.cash_flow_items import CONSTANTS, FORM3_LINES, PREDEFINED


def create_cash_flow_items():
    """Create missing predefined Cash Flow Items (idempotent) and fill empty constants."""
    if not frappe.db.table_exists("Cash Flow Item"):
        return

    for predefined_id, title, direction, activity in PREDEFINED:
        if frappe.db.exists("Cash Flow Item", {"predefined_id": predefined_id}):
            continue
        receipt_line, payment_line = FORM3_LINES.get(predefined_id, ("", ""))
        doc = frappe.get_doc({
            "form3_receipt_line": receipt_line,
            "form3_payment_line": payment_line,
            "doctype": "Cash Flow Item",
            "title": title,
            "is_group": 0,
            "direction": direction,
            "cash_flow_activity": activity,
            "predefined_id": predefined_id,
        })
        doc.flags.ignore_permissions = True
        doc.insert()

    if not frappe.db.exists("DocType", "BeeOne Settings"):
        return
    meta = frappe.get_meta("BeeOne Settings")
    for field, predefined_id in CONSTANTS.items():
        if not meta.has_field(field):
            continue
        if frappe.db.get_single_value("BeeOne Settings", field):
            continue
        name = frappe.db.get_value("Cash Flow Item", {"predefined_id": predefined_id}, "name")
        frappe.db.set_single_value("BeeOne Settings", field, name)
