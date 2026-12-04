# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Lossless migration for DocType Change Log View (T-1019).
Source of truth: docs/адміністрування/журнал-змін.md
"""

import frappe


def execute():
    """Migrate Change Log View to add period_from, period_to, limit columns if table exists."""
    if not frappe.db.table_exists("Change Log View"):
        return

    columns = frappe.db.get_table_columns("Change Log View")

    if "period_from" not in columns:
        frappe.db.sql('ALTER TABLE "tabChange Log View" ADD COLUMN IF NOT EXISTS "period_from" timestamp')

    if "period_to" not in columns:
        frappe.db.sql('ALTER TABLE "tabChange Log View" ADD COLUMN IF NOT EXISTS "period_to" timestamp')

    if "limit" not in columns:
        frappe.db.sql('ALTER TABLE "tabChange Log View" ADD COLUMN IF NOT EXISTS "limit" integer DEFAULT 100')

    frappe.db.sql(
        """
        UPDATE "tabChange Log View"
        SET "limit" = 100
        WHERE "limit" IS NULL OR "limit" = 0
        """
    )

    frappe.db.commit()
