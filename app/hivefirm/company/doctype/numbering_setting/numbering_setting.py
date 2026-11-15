# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from hivefirm.company import enums

DOCTYPE = "Numbering Setting"

# The platform DocType already has every field; HiveFirm overrides what differs from the spec.
PROPERTIES = [
    ("scope", "length", "140", "Int"),
    ("scope_field", "length", "140", "Int"),
    ("date_field", "length", "140", "Int"),
    ("prefix", "length", "50", "Int"),
    ("prefix", "reqd", "0", "Check"),
    ("separator", "length", "5", "Int"),
    ("digits", "default", "8", "Text"),
    ("digits", "reqd", "1", "Check"),
    ("scope_chars", "default", "0", "Text"),
    ("reset", "options", None, "Text"),
    ("reset", "default", "yearly", "Text"),
    ("reset", "reqd", "1", "Check"),
    ("setting_key", "length", "140", "Int"),
]

# Platform values of `reset` before HiveFirm lowercased them.
_LEGACY_RESET = {"Never": "never", "Yearly": "yearly", "Monthly": "monthly"}

ADMIN_ROLE = "Адміністратор"


def ensure_fields():
    """Idempotently override platform Numbering Setting metadata and permissions."""
    for fieldname, prop, value, prop_type in PROPERTIES:
        if prop == "options":
            value = enums.options("numbering_reset")
        make_property_setter(DOCTYPE, fieldname, prop, value, prop_type, validate_fields_for_doctype=False)
    _migrate_reset_values()
    _ensure_permissions()
    frappe.clear_cache(doctype=DOCTYPE)


def _migrate_reset_values():
    for old, new in _LEGACY_RESET.items():
        frappe.db.sql("update `tabNumbering Setting` set reset=%s where reset=%s", (new, old))


def _ensure_permissions():
    """Everybody reads; only the administrator creates and changes (System Manager kept)."""
    wanted = [
        {"role": "All", "read": 1},
        {"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1},
        {"role": ADMIN_ROLE, "read": 1, "write": 1, "create": 1, "delete": 1},
    ]
    for perm in wanted:
        if not frappe.db.exists("Role", perm["role"]):
            continue
        filters = {"parent": DOCTYPE, "role": perm["role"], "permlevel": 0}
        name = frappe.db.get_value("Custom DocPerm", filters)
        if name:
            frappe.db.set_value("Custom DocPerm", name, {k: v for k, v in perm.items() if k != "role"})
            continue
        frappe.get_doc({"doctype": "Custom DocPerm", "parent": DOCTYPE, "permlevel": 0, **perm}).insert(
            ignore_permissions=True
        )
