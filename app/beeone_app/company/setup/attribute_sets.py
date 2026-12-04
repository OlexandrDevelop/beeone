"""Predefined attribute set «Загальні» for every attribute scope (KOM-147)."""

import frappe

from beeone_app.company import enums

COMMON_TITLE = "Загальні"


def common_set(scope):
    """Name of the predefined «Загальні» set of the scope, or None."""
    return frappe.db.get_value(
        "Additional Attribute", {"scope": scope, "predefined": 1}, "name"
    )


def ensure_common_sets():
    """Create the missing «Загальні» set of every scope; idempotent."""
    if not frappe.db.table_exists("Additional Attribute"):
        return
    for scope, _label in enums.ENUMS["attribute_scope"]:
        if common_set(scope):
            continue
        doc = frappe.get_doc(
            {
                "doctype": "Additional Attribute",
                "title": COMMON_TITLE,
                "scope": scope,
                "predefined": 1,
                "disabled": 0,
            }
        )
        # The set exists for every scope even if its functional option is off (KOM-146 would refuse it).
        doc.flags.ignore_validate = True
        doc.insert(ignore_permissions=True)
