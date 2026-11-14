# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми продажів."""

from hivefirm.tests.factories import make_tag

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_customer_order_state(**values):
    """Створює Customer Order State з унікальним кодом і назвою."""
    tag = make_tag(6)
    defaults = {
        "doctype": "Customer Order State",
        "code": tag[:9],
        "title": f"Customer order state {tag}",
        "state_group": "open",
        "color": None,
        "sort_order": 0,
        "for_work_orders": 0,
        "comment": None,
        "deletion_mark": 0,
        "predefined_id": None,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.sales.doctype.customer_order_state.customer_order_state import CustomerOrderState

    return CustomerOrderState(defaults)
