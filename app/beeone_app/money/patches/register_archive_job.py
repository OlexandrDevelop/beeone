# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Patch registering the daily archiving of bank statement lines as a Scheduled Job Type (GRO-270): idempotent."""

import frappe

METHOD = "beeone_app.money.tasks.archive_statement_lines.archive_statement_lines"


def ensure_archive_job():
    if frappe.db.exists("Scheduled Job Type", {"method": METHOD}):
        return
    frappe.get_doc(
        {
            "doctype": "Scheduled Job Type",
            "method": METHOD,
            "frequency": "Daily",
            "stopped": 0,
        }
    ).insert(ignore_permissions=True)


def execute():
    ensure_archive_job()
