# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Lossless migration for DocType Mailing Opt Out to align with documentation contract."""

import frappe


def execute():
    """Migrate Mailing Opt Out to add channel, address, opted_out_at, source, mailing, comment."""
    if not frappe.db.table_exists("Mailing Opt Out"):
        return

    columns = frappe.db.get_table_columns("Mailing Opt Out")

    if "channel" not in columns:
        frappe.db.sql('ALTER TABLE "tabMailing Opt Out" ADD COLUMN IF NOT EXISTS "channel" varchar(50)')

    if "address" not in columns:
        frappe.db.sql('ALTER TABLE "tabMailing Opt Out" ADD COLUMN IF NOT EXISTS "address" varchar(250)')

    if "opted_out_at" not in columns:
        frappe.db.sql('ALTER TABLE "tabMailing Opt Out" ADD COLUMN IF NOT EXISTS "opted_out_at" timestamp')

    if "source" not in columns:
        frappe.db.sql('ALTER TABLE "tabMailing Opt Out" ADD COLUMN IF NOT EXISTS "source" varchar(50) DEFAULT \'manual\'')

    if "mailing" not in columns:
        frappe.db.sql('ALTER TABLE "tabMailing Opt Out" ADD COLUMN IF NOT EXISTS "mailing" varchar(140)')

    if "comment" not in columns:
        frappe.db.sql('ALTER TABLE "tabMailing Opt Out" ADD COLUMN IF NOT EXISTS "comment" varchar(250)')

    # Migrate from legacy columns
    if "channel_type" in columns:
        frappe.db.sql(
            """
            UPDATE "tabMailing Opt Out"
            SET "channel" = "channel_type"
            WHERE "channel" IS NULL OR "channel" = ''
            """
        )

    if "channel_value" in columns:
        frappe.db.sql(
            """
            UPDATE "tabMailing Opt Out"
            SET "address" = "channel_value"
            WHERE "address" IS NULL OR "address" = ''
            """
        )

    if "opt_out_date" in columns:
        frappe.db.sql(
            """
            UPDATE "tabMailing Opt Out"
            SET "opted_out_at" = "opt_out_date"::timestamp
            WHERE "opted_out_at" IS NULL
            """
        )

    # Defaults
    frappe.db.sql(
        """
        UPDATE "tabMailing Opt Out"
        SET "source" = 'manual'
        WHERE "source" IS NULL OR "source" = ''
        """
    )

    frappe.db.sql(
        """
        UPDATE "tabMailing Opt Out"
        SET "opted_out_at" = NOW()
        WHERE "opted_out_at" IS NULL
        """
    )

    frappe.db.sql(
        """
        UPDATE "tabMailing Opt Out"
        SET "address" = LOWER(TRIM("address"))
        WHERE "channel" = 'email' AND "address" IS NOT NULL
        """
    )

    frappe.db.commit()
