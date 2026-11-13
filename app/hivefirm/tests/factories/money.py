# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for the money subsystem."""

import frappe


def make_cash_flow_item(
    title="Cash Flow Item",
    direction=None,
    is_group=False,
    parent_item=None,
    cash_flow_activity="operating",
    **values,
):
    """Create and save a Cash Flow Item for tests."""
    data = {
        "doctype": "Cash Flow Item",
        "title": title,
        "is_group": int(bool(is_group)),
        "parent_item": parent_item,
        "cash_flow_activity": None if is_group else cash_flow_activity,
        "deletion_mark": 0,
    }
    if not is_group and direction is not None:
        data["direction"] = direction
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc

