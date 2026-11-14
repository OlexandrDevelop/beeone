# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Test data factories for the products module."""

from hivefirm.tests.factories import make_tag

import frappe


def make_uom(**values):
    """Create a UOM with unique default name and symbol."""
    tag = make_tag()
    defaults = {
        "doctype": "UOM",
        "uom_name": f"Test unit {tag}",
        "symbol": f"u{tag}",
        "is_integer": 0,
        "deletion_mark": 0,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc
