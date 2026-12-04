# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Lossless migration for DocType Supplier Order State to align with documentation contract."""

import frappe


def execute():
    """Migrate Supplier Order State to add code, state_group, sort_order, comment, predefined_id."""
    if not frappe.db.table_exists("Supplier Order State"):
        return

    columns = frappe.db.get_table_columns("Supplier Order State")

    if "code" not in columns:
        frappe.db.sql('ALTER TABLE "tabSupplier Order State" ADD COLUMN IF NOT EXISTS "code" varchar(9)')

    if "state_group" not in columns:
        frappe.db.sql('ALTER TABLE "tabSupplier Order State" ADD COLUMN IF NOT EXISTS "state_group" varchar(50) DEFAULT \'open\'')

    if "sort_order" not in columns:
        frappe.db.sql('ALTER TABLE "tabSupplier Order State" ADD COLUMN IF NOT EXISTS "sort_order" integer DEFAULT 10')

    if "comment" not in columns:
        frappe.db.sql('ALTER TABLE "tabSupplier Order State" ADD COLUMN IF NOT EXISTS "comment" text')

    if "predefined_id" not in columns:
        frappe.db.sql('ALTER TABLE "tabSupplier Order State" ADD COLUMN IF NOT EXISTS "predefined_id" varchar(40)')

    # If legacy state_type column exists, migrate data to state_group
    if "state_type" in columns:
        frappe.db.sql(
            """
            UPDATE "tabSupplier Order State"
            SET "state_group" = CASE
                WHEN "state_type" = 'cancelled' THEN 'canceled'
                ELSE "state_type"
            END
            WHERE "state_group" IS NULL OR "state_group" = '' OR "state_group" = 'open'
            """
        )

    # Find highest existing numeric code if any
    rows_with_code = frappe.db.sql(
        """
        SELECT code FROM "tabSupplier Order State"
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
        SELECT name FROM "tabSupplier Order State"
        WHERE code IS NULL OR code = ''
        ORDER BY creation ASC, name ASC
        """
    )

    for r in rows_without_code:
        row_name = r[0] if isinstance(r, (list, tuple)) else r.get("name")
        max_code += 1
        new_code = f"{max_code:09d}"
        frappe.db.sql(
            'UPDATE "tabSupplier Order State" SET "code" = %s WHERE "name" = %s',
            (new_code, row_name),
        )

    # Seed predefined states if missing
    predefined = [
        {"id": "state_open", "title": "Відкрите", "group": "open", "sort": 10},
        {"id": "state_in_progress", "title": "В роботі", "group": "in_progress", "sort": 20},
        {"id": "state_completed", "title": "Завершене", "group": "completed", "sort": 30},
        {"id": "state_canceled", "title": "Скасоване", "group": "canceled", "sort": 40},
    ]

    for item in predefined:
        exists = frappe.db.sql(
            """
            SELECT name FROM "tabSupplier Order State"
            WHERE predefined_id = %s OR title = %s
            LIMIT 1
            """,
            (item["id"], item["title"]),
        )
        if exists:
            frappe.db.sql(
                """
                UPDATE "tabSupplier Order State"
                SET predefined_id = %s, state_group = %s
                WHERE name = %s
                """,
                (item["id"], item["group"], exists[0][0]),
            )
        else:
            max_code += 1
            code = f"{max_code:09d}"
            frappe.db.sql(
                """
                INSERT INTO "tabSupplier Order State"
                (name, creation, modified, modified_by, owner, docstatus, idx, code, title, state_group, sort_order, predefined_id, deletion_mark)
                VALUES (%s, NOW(), NOW(), 'Administrator', 'Administrator', 0, 0, %s, %s, %s, %s, %s, 0)
                """,
                (code, code, item["title"], item["group"], item["sort"], item["id"]),
            )

    frappe.db.commit()
