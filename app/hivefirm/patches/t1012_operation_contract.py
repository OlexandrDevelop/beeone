# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Data-preserving migration patch for Operation (T-1012)."""
import frappe


def execute():
    if not frappe.db.table_exists("Operation"):
        return

    columns = set(frappe.db.get_table_columns("Operation"))

    for name, pg, maria in [
        ("item", "varchar(140)", "varchar(140)"),
        ("norm_hours", "numeric(8,2) DEFAULT 1.0", "decimal(8,2) DEFAULT 1.0"),
        ("rate", "numeric(15,2) DEFAULT 0.0", "decimal(15,2) DEFAULT 0.0"),
        ("resource_kind", "varchar(140)", "varchar(140)"),
        ("work_kind", "varchar(140)", "varchar(140)"),
        ("description", "text", "text"),
    ]:
        if name not in columns:
            frappe.db.multisql({
                "postgres": f'ALTER TABLE "tabOperation" ADD COLUMN "{name}" {pg}',
                "mariadb": f'ALTER TABLE `tabOperation` ADD COLUMN `{name}` {maria}',
            })

    frappe.client_cache.delete_value("table_columns::tabOperation")

    if "standard_time_minutes" in columns:
        frappe.db.sql(
            """UPDATE `tabOperation`
               SET norm_hours = standard_time_minutes / 60.0
               WHERE (norm_hours IS NULL OR norm_hours = 0) AND standard_time_minutes IS NOT NULL"""
        )

    if "standard_rate" in columns:
        frappe.db.sql(
            """UPDATE `tabOperation`
               SET rate = standard_rate
               WHERE (rate IS NULL OR rate = 0) AND standard_rate IS NOT NULL"""
        )

    if "comment" in columns:
        frappe.db.sql(
            """UPDATE `tabOperation`
               SET description = comment
               WHERE (description IS NULL OR description = '') AND comment IS NOT NULL"""
        )
