# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for administration test data."""

import random
import string

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def _tag(length=6):
    return "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(length))


def make_access_profile(**values):
    """Create an Access Profile, including its supplied role rows."""
    tag = _tag()
    defaults = {
        "doctype": "Access Profile",
        "name": f"access_profile_{tag}",
        "title": f"Access Profile {tag}",
        "description": None,
        "deletion_mark": 0,
        "roles": [],
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.administration.doctype.access_profile.access_profile import AccessProfile
    return AccessProfile(defaults)


def make_exchange_rule(**values):
    """Create a saved Exchange Rule with valid defaults."""
    tag = _tag()
    defaults = {
        "doctype": "Exchange Rule",
        "title": f"Exchange Rule {tag}",
        "exchange_direction": "import",
        "target_doctype": None,
        "format": "json",
        "schedule": None,
        "is_active": 1,
        "deletion_mark": 0,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.administration.doctype.exchange_rule.exchange_rule import ExchangeRule
    return ExchangeRule(defaults)
