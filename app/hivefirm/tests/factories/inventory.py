"""Factories for inventory test data."""

import frappe

from hivefirm.tests.factories import make_tag
from hivefirm.tests.factories.company import make_business_unit


def make_storage_bin(**values):
    """Create a Storage Bin element; the owner is a new warehouse with bins unless `warehouse` is given."""
    doc_values = {"doctype": "Storage Bin", "title": f"Комірка {make_tag(8)}", "is_group": 0}
    if not values.get("warehouse"):
        doc_values["warehouse"] = make_business_unit(unit_type="warehouse", use_bins=1).name
    doc_values.update(values)
    return frappe.get_doc(doc_values).insert()
