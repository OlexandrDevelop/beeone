# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Test data factories for the finance module."""

try:
    from hivefirm.tests.factories import make_tag
except (ImportError, ModuleNotFoundError):
    import random
    import string

    def make_tag(n=6, alphabet=string.ascii_lowercase + string.digits):
        return "".join(random.choice(alphabet) for _ in range(n))

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_business_line(**values):
    """Create a Business Line document with a unique default title."""
    tag = make_tag(6)
    defaults = {
        "doctype": "Business Line",
        "title": f"Business Line {tag}",
        "is_overhead": 0,
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.finance.doctype.business_line.business_line import BusinessLine

    return BusinessLine(defaults)


def make_management_account(**values):
    """Create a Management Account document with unique default code and title."""
    tag = make_tag(6)
    defaults = {
        "doctype": "Management Account",
        "code": f"M{tag[:5]}",
        "title": f"Management Account {tag}",
        "account_type": "active",
        "is_group": 0,
        "off_balance": 0,
        "currency_accounting": 0,
        "quantity_accounting": 0,
        "deletion_mark": 0,
        "subconto": [],
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.finance.doctype.management_account.management_account import ManagementAccount

    return ManagementAccount(defaults)
