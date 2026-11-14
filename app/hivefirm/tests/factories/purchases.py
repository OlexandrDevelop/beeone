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
    state_group = values.get("state_group") or values.get("state_type") or "open"
    if state_group == "cancelled":
        state_group = "canceled"
    defaults = {
        "doctype": "Supplier Order State",
        "title": f"Supplier Order State {tag}",
        "state_group": state_group,
        "color": "#1e88e5",
        "deletion_mark": 0,
    }
    defaults.update(values)
    defaults["state_group"] = state_group

    if frappe and hasattr(frappe, "get_doc"):
        meta = frappe.get_meta("Supplier Order State")
        fieldnames = {f.fieldname for f in meta.fields}
        if "state_type" in defaults and "state_type" not in fieldnames:
            defaults.pop("state_type", None)

        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.purchases.doctype.supplier_order_state.supplier_order_state import SupplierOrderState
    return SupplierOrderState(defaults)
