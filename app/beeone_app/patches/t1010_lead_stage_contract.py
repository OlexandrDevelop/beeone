# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Data-preserving migration patch for Lead Stage (T-1010)."""
import frappe


def execute():
    if not frappe.db.table_exists("Lead Stage"):
        return

    columns = set(frappe.db.get_table_columns("Lead Stage"))

    for name, pg, maria in [
        ("code", "varchar(9)", "varchar(9)"),
        ("stage_kind", "varchar(140)", "varchar(140)"),
        ("sort_order", "int DEFAULT 0", "int DEFAULT 0"),
        ("probability", "numeric(5,2) DEFAULT 0", "decimal(5,2) DEFAULT 0"),
        ("is_inactive", "smallint DEFAULT 0", "int DEFAULT 0"),
    ]:
        if name not in columns:
            frappe.db.multisql({
                "postgres": f'ALTER TABLE "tabLead Stage" ADD COLUMN "{name}" {pg}',
                "mariadb": f'ALTER TABLE `tabLead Stage` ADD COLUMN `{name}` {maria}',
            })

    frappe.client_cache.delete_value("table_columns::tabLead Stage")

    if "stage_order" in columns:
        frappe.db.sql(
            """UPDATE `tabLead Stage`
               SET sort_order = stage_order
               WHERE (sort_order IS NULL OR sort_order = 0) AND stage_order IS NOT NULL"""
        )

    if "stage_type" in columns:
        frappe.db.sql(
            """UPDATE `tabLead Stage`
               SET stage_kind = CASE
                   WHEN stage_type = 'in_progress' THEN 'open'
                   WHEN stage_type = 'won' THEN 'won'
                   WHEN stage_type = 'lost' THEN 'lost'
                   ELSE 'open'
               END
               WHERE (stage_kind IS NULL OR stage_kind = '') AND stage_type IS NOT NULL"""
        )
