# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Test data factories for the payroll subsystem."""

import frappe

from hivefirm.tests.factories import make_tag


def make_position(**values):
    """Create and save a Position with a unique default title."""
    data = {
        "doctype": "Position",
        "title": f"Менеджер з продажу{make_tag()}",
    }
    data.update(values)
    position = frappe.get_doc(data)
    position.insert(ignore_permissions=True)
    return position
