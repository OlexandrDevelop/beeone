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


def make_vat_rate(**values):
    """Create a VAT rate using documented fields; server assigns the code."""
    defaults = {"doctype": "VAT Rate", "vat_name": "VAT " + make_tag(6), "vat_kind": "taxable", "rate": 20.0, "disabled": 0}
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def make_item_category(**values):
    """Create an Item Category using documented fields; server assigns category_code."""
    defaults = {
        "doctype": "Item Category",
        "category_name": "Категорія " + make_tag(),
        "use_variants": 0,
        "disabled": 0,
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc

