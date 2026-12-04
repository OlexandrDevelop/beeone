# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined lead stages «Новий», «Виграно», «Втрачено» on an existing site (CRM-01-1, T-2511). Idempotent."""

import frappe

from beeone_app.crm.setup.lead_stages import ensure_predefined_stages


def execute():
    frappe.reload_doc("crm", "doctype", "lead_stage")
    ensure_predefined_stages()
    frappe.db.commit()
