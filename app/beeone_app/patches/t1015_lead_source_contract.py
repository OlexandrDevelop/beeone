# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Lossless migration for DocType Lead Source to align with documentation contract."""

import frappe


def execute():
    """Migrate Lead Source to add code, description, monthly_cost, is_inactive and populate code."""
    if not frappe.db.table_exists("Lead Source"):
        return

    columns = frappe.db.get_table_columns("Lead Source")

    if "code" not in columns:
        frappe.db.sql('ALTER TABLE "tabLead Source" ADD COLUMN IF NOT EXISTS "code" varchar(9)')

    if "description" not in columns:
        frappe.db.sql('ALTER TABLE "tabLead Source" ADD COLUMN IF NOT EXISTS "description" text')

    if "monthly_cost" not in columns:
        frappe.db.sql('ALTER TABLE "tabLead Source" ADD COLUMN IF NOT EXISTS "monthly_cost" decimal(15,2) DEFAULT 0')

    if "is_inactive" not in columns:
        frappe.db.sql('ALTER TABLE "tabLead Source" ADD COLUMN IF NOT EXISTS "is_inactive" smallint DEFAULT 0')

    # If legacy comment column exists, migrate to description
    if "comment" in columns:
        frappe.db.sql(
            """
            UPDATE "tabLead Source"
            SET "description" = "comment"
            WHERE ("description" IS NULL OR "description" = '')
              AND "comment" IS NOT NULL AND "comment" != ''
            """
        )

    # Find highest existing numeric code if any
    rows_with_code = frappe.db.sql(
        """
        SELECT code FROM "tabLead Source"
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
        SELECT name FROM "tabLead Source"
        WHERE code IS NULL OR code = ''
        ORDER BY creation ASC, name ASC
        """
    )

    for r in rows_without_code:
        row_name = r[0] if isinstance(r, (list, tuple)) else r.get("name")
        max_code += 1
        new_code = f"{max_code:09d}"
        frappe.db.sql(
            'UPDATE "tabLead Source" SET "code" = %s WHERE "name" = %s',
            (new_code, row_name),
        )

    frappe.db.commit()
