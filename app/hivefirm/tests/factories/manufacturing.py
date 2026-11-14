# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for manufacturing test data."""

import string

from hivefirm.tests.factories import make_tag

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_operation(**values):
    """Create an Operation with unique default code and title."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {
        "doctype": "Operation",
        "code": tag,
        "title": f"Operation {tag}",
        "standard_time_minutes": 0,
        "standard_rate": 0,
        "comment": None,
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.manufacturing.doctype.operation.operation import Operation
    return Operation(defaults)
