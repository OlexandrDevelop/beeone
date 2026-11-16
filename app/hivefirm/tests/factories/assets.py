"""Factories for assets test data."""

import frappe

from hivefirm.tests.factories import make_tag


def make_fixed_asset(**values):
    """Create a Fixed Asset element (no organization: the owner comes from the register «Майно»)."""
    doc_values = {
        "doctype": "Fixed Asset",
        "title": f"Актив {make_tag(8)}",
        "is_group": 0,
        "asset_group": "machinery",
        "depreciation_method": "straight_line",
        "useful_life_months": 60,
    }
    doc_values.update(values)
    return frappe.get_doc(doc_values).insert()
