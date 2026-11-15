# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Lossless migration for DocType UOM to align with documentation contract."""

import frappe


def execute():
    """Migrate UOM deletion_mark to disabled preserving existing rows."""
    if not frappe.db.table_exists("UOM"):
        return

    # Read the live schema: get_table_columns is cached and may predate the legacy column.
    columns = frappe.db.sql_list(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'tabUOM' AND table_schema = current_schema()"
    )
    if "deletion_mark" in columns:
        if "disabled" not in columns:
            frappe.db.sql('ALTER TABLE "tabUOM" ADD COLUMN IF NOT EXISTS "disabled" smallint DEFAULT 0')
        frappe.db.sql(
            'UPDATE "tabUOM" SET "disabled" = COALESCE("deletion_mark", 0) '
            'WHERE "disabled" IS NULL OR "disabled" = 0'
        )
        frappe.db.commit()
