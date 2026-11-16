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
    title = values.pop("title", f"Operation {tag}")
    norm_hours = values.pop("norm_hours", None)
    if norm_hours is None:
        std_min = values.pop("standard_time_minutes", None)
        norm_hours = float(std_min) / 60.0 if std_min is not None else 1.0
    rate = values.pop("rate", values.pop("standard_rate", 100.0))
    description = values.pop("description", values.pop("comment", None))

    defaults = {
        "doctype": "Operation",
        "code": f"OP{tag[:5]}",
        "name": title,
        "title": title,
        "item": None,
        "norm_hours": norm_hours,
        "rate": rate,
        "resource_kind": None,
        "work_kind": None,
        "description": description,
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


def make_bill_of_materials(**values):
    """Create a Bill of Materials with a unique title, a stock product and one material row."""
    from hivefirm.tests.factories.products import make_item

    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    item = values.pop("item", None) or make_item().name
    materials = values.pop("materials", None)
    if materials is None:
        materials = [{"item": make_item().name, "qty": 1}]
    defaults = {
        "doctype": "Bill of Materials",
        "title": f"Специфікація {tag}",
        "item": item,
        "qty": 1,
        "materials": materials,
    }
    defaults.update(values)
    return frappe.get_doc(defaults).insert(ignore_permissions=True)
