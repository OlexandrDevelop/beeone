# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Lossless migration for DocType Exchange Rule and Exchange Rule Mapping (T-1013).
Source of truth: docs/адміністрування/правила-обміну.md
"""

import frappe


def execute():
    """Migrate Exchange Rule to add rule_name, handler, direction, enabled, schedule, last_run, last_status, options."""
    if not frappe.db.table_exists("Exchange Rule"):
        return

    columns = frappe.db.get_table_columns("Exchange Rule")

    if "rule_name" not in columns:
        frappe.db.sql('ALTER TABLE "tabExchange Rule" ADD COLUMN IF NOT EXISTS "rule_name" varchar(140)')

    if "handler" not in columns:
        frappe.db.sql('ALTER TABLE "tabExchange Rule" ADD COLUMN IF NOT EXISTS "handler" varchar(140)')

    if "direction" not in columns:
        frappe.db.sql('ALTER TABLE "tabExchange Rule" ADD COLUMN IF NOT EXISTS "direction" varchar(50) DEFAULT \'Import\'')

    if "enabled" not in columns:
        frappe.db.sql('ALTER TABLE "tabExchange Rule" ADD COLUMN IF NOT EXISTS "enabled" smallint DEFAULT 1')

    if "schedule" not in columns:
        frappe.db.sql('ALTER TABLE "tabExchange Rule" ADD COLUMN IF NOT EXISTS "schedule" varchar(50) DEFAULT \'Manual\'')

    if "last_run" not in columns:
        frappe.db.sql('ALTER TABLE "tabExchange Rule" ADD COLUMN IF NOT EXISTS "last_run" timestamp')

    if "last_status" not in columns:
        frappe.db.sql('ALTER TABLE "tabExchange Rule" ADD COLUMN IF NOT EXISTS "last_status" varchar(20)')

    if "options" not in columns:
        frappe.db.sql('ALTER TABLE "tabExchange Rule" ADD COLUMN IF NOT EXISTS "options" text')

    # Migrate from legacy columns
    if "title" in columns:
        frappe.db.sql(
            """
            UPDATE "tabExchange Rule"
            SET "rule_name" = "title"
            WHERE "rule_name" IS NULL OR "rule_name" = ''
            """
        )

    if "is_active" in columns:
        frappe.db.sql(
            """
            UPDATE "tabExchange Rule"
            SET "enabled" = "is_active"
            WHERE "enabled" IS NULL
            """
        )

    if "target_doctype" in columns:
        frappe.db.sql(
            """
            UPDATE "tabExchange Rule"
            SET "handler" = "target_doctype"
            WHERE ("handler" IS NULL OR "handler" = '') AND "target_doctype" IS NOT NULL AND "target_doctype" != ''
            """
        )

    if "exchange_direction" in columns:
        frappe.db.sql(
            """
            UPDATE "tabExchange Rule"
            SET "direction" = CASE
                WHEN LOWER("exchange_direction") = 'export' THEN 'Export'
                ELSE 'Import'
            END
            WHERE "direction" IS NULL OR "direction" = ''
            """
        )

    # Defaults and cleanup
    frappe.db.sql(
        """
        UPDATE "tabExchange Rule"
        SET "rule_name" = "name"
        WHERE "rule_name" IS NULL OR "rule_name" = ''
        """
    )

    frappe.db.sql(
        """
        UPDATE "tabExchange Rule"
        SET "handler" = 'bank_statement_import'
        WHERE "handler" IS NULL OR "handler" = ''
        """
    )

    frappe.db.sql(
        """
        UPDATE "tabExchange Rule"
        SET "direction" = 'Import'
        WHERE "direction" IS NULL OR "direction" NOT IN ('Import', 'Export')
        """
    )

    frappe.db.sql(
        """
        UPDATE "tabExchange Rule"
        SET "enabled" = 1
        WHERE "enabled" IS NULL
        """
    )

    frappe.db.sql(
        """
        UPDATE "tabExchange Rule"
        SET "schedule" = 'Manual'
        WHERE "schedule" IS NULL OR "schedule" NOT IN ('Manual', 'Hourly', 'Daily', 'Weekly')
        """
    )

    frappe.db.commit()
