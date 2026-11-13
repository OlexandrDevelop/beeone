# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми «ціноутворення» (pricing)."""

import string
from hivefirm.tests.factories import make_tag

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_discount_type(**values):
    """Фабрика для створення запису Discount Type з унікальною назвою."""
    tag = make_tag(6, alphabet=string.ascii_lowercase + string.digits)
    defaults = {
        "doctype": "Discount Type",
        "name": f"discount_{tag}",
        "title": f"Discount {tag}",
        "discount_method": "percent",
        "value": 10.0,
        "is_markup": 0,
        "comment": None,
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.pricing.doctype.discount_type.discount_type import DiscountType
    doc = DiscountType(defaults)
    return doc
