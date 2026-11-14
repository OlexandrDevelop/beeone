# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for purchases test data."""

import string

from hivefirm.tests.factories import make_tag

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_supplier_order_state(**values):
    """Create a Supplier Order State test record with a unique default title."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {
        "doctype": "Supplier Order State",
        "name": f"supplier_order_state_{tag}",
        "title": f"Supplier Order State {tag}",
        "state_type": "open",
        "color": "#1e88e5",
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.purchases.doctype.supplier_order_state.supplier_order_state import SupplierOrderState
    return SupplierOrderState(defaults)
