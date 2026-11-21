"""Add the provenance marker without adopting an unrelated custom field.

Source: docs/адміністрування/групи-доступу.md, synchronization of group rights.
Existing manual User Permissions and their identities must survive upgrades.
"""
import json
from pathlib import Path

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def execute():
    definition = json.loads((Path(__file__).parent / "custom/user_permission.json").read_text())
    field = definition["custom_fields"][0]
    existing = frappe.db.get_value(
        "Custom Field", {"dt": "User Permission", "fieldname": field["fieldname"]},
        ["name", "fieldtype", "module", "label"], as_dict=True,
    )
    if existing:
        if any(existing.get(key) != field[key] for key in ("fieldtype", "module", "label")):
            raise frappe.ValidationError(
                "User Permission.access_group_source conflicts with an existing custom field; "
                "resolve the field ownership before migrating"
            )
        return
    if frappe.get_meta("User Permission").has_field(field["fieldname"]):
        raise frappe.ValidationError("User Permission.access_group_source already exists as a standard field")
    create_custom_fields({"User Permission": [field]}, update=False)
