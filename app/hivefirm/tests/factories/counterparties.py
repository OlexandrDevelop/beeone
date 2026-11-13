# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Test data factories for the counterparties module."""

from hivefirm.tests.factories import make_tag

import frappe


def make_counterparty_access_group(**values):
    """Create a Counterparty Access Group with a unique default name."""
    tag = make_tag()
    defaults = {
        "doctype": "Counterparty Access Group",
        "access_group_name": f"Access Group {tag}",
        "comment": None,
        "deletion_mark": 0,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc
