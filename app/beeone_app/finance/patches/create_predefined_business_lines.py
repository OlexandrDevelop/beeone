# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Patch to create predefined Business Line records."""

import frappe
from beeone_app.finance.data.business_lines import PREDEFINED


def ensure_predefined_business_lines():
    """Create missing predefined business lines and link existing ones by title idempotently."""
    if not frappe.db.table_exists("Business Line"):
        return

    for predefined_id, title, is_overhead in PREDEFINED:
        # If an element with this predefined_id already exists, preserve it as-is
        if frappe.db.exists("Business Line", {"predefined_id": predefined_id}):
            continue

        # If an existing element already has the target title, attach predefined_id
        existing_name = frappe.db.get_value("Business Line", {"title": title})
        if existing_name:
            values_to_update = {
                "predefined_id": predefined_id,
                "is_overhead": is_overhead,
            }
            existing_code = frappe.db.get_value("Business Line", existing_name, "code")
            if not existing_code:
                values_to_update["code"] = str(existing_name)[:9]
            frappe.db.set_value(
                "Business Line",
                existing_name,
                values_to_update,
                update_modified=False,
            )
        else:
            doc = frappe.get_doc({
                "doctype": "Business Line",
                "title": title,
                "is_overhead": is_overhead,
                "predefined_id": predefined_id,
            })
            doc.flags.ignore_permissions = True
            doc.insert()


def execute():
    # the helper is also called at runtime (install, setup, tests) and leaves the commit to its caller
    ensure_predefined_business_lines()
    frappe.db.commit()
