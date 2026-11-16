# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for retail test data (Fiscal Device Setting)."""

import frappe
from hivefirm.tests.factories import make, make_tag


def make_fiscal_device_setting(**values):
    """Create a Fiscal Device Setting with unique title and fiscal number."""
    while True:
        fiscal_number = "1" + make_tag(8, "0123456789")
        if not frappe.db.exists("Fiscal Device Setting", {"fiscal_number": fiscal_number}):
            break
    data = {
        "doctype": "Fiscal Device Setting",
        "title": f"ФП {make_tag()}",
        "organization": values.get("organization") or make("Organization").name,
        "provider": "emulator",
        "fiscal_number": fiscal_number,
    }
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc
