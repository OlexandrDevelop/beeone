# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Lossless migration for DocType Resource Kind to align with documentation contract."""

import frappe


def execute():
    """Migrate Resource Kind to add code and color columns and populate codes for existing rows."""
    if not frappe.db.table_exists("Resource Kind"):
        return

    columns = frappe.db.get_table_columns("Resource Kind")

    if "code" not in columns:
        frappe.db.sql('ALTER TABLE "tabResource Kind" ADD COLUMN IF NOT EXISTS "code" varchar(9)')

    if "color" not in columns:
        frappe.db.sql('ALTER TABLE "tabResource Kind" ADD COLUMN IF NOT EXISTS "color" varchar(7)')

    # Find highest existing numeric code if any
    rows_with_code = frappe.db.sql(
        """
        SELECT code FROM "tabResource Kind"
        WHERE code IS NOT NULL AND code != ''
        """
    )
    max_code = 0
    for r in rows_with_code:
        val = r[0] if isinstance(r, (list, tuple)) else r.get("code")
        if val and str(val).isdigit():
            num = int(val)
            if num > max_code:
                max_code = num

    # Populate code for rows without code
    rows_without_code = frappe.db.sql(
        """
        SELECT name FROM "tabResource Kind"
        WHERE code IS NULL OR code = ''
        ORDER BY creation ASC, name ASC
        """
    )

    for r in rows_without_code:
        row_name = r[0] if isinstance(r, (list, tuple)) else r.get("name")
        max_code += 1
        new_code = f"{max_code:09d}"
        frappe.db.sql(
            'UPDATE "tabResource Kind" SET "code" = %s WHERE "name" = %s',
            (new_code, row_name),
        )

    # Set default resource_type if null
    if "resource_type" in columns:
        frappe.db.sql(
            """
            UPDATE "tabResource Kind"
            SET "resource_type" = 'equipment'
            WHERE "resource_type" IS NULL OR "resource_type" = ''
            """
        )

    frappe.db.commit()
