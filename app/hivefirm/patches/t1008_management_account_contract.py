# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Data-preserving migration patch for Management Account (T-1008)."""
import frappe


def execute():
    if not frappe.db.table_exists("Management Account"):
        return

    columns = set(frappe.db.get_table_columns("Management Account"))

    for name, pg, maria in [
        ("currency_accounting", "smallint DEFAULT 0", "int DEFAULT 0"),
        ("quantity_accounting", "smallint DEFAULT 0", "int DEFAULT 0"),
        ("predefined_id", "varchar(40)", "varchar(40)"),
    ]:
        if name not in columns:
            frappe.db.multisql({
                "postgres": f'ALTER TABLE "tabManagement Account" ADD COLUMN "{name}" {pg}',
                "mariadb": f'ALTER TABLE `tabManagement Account` ADD COLUMN `{name}` {maria}',
            })

    frappe.client_cache.delete_value("table_columns::tabManagement Account")

    if "currency_tracking" in columns:
        frappe.db.sql(
            """UPDATE `tabManagement Account`
               SET currency_accounting = currency_tracking
               WHERE (currency_accounting IS NULL OR currency_accounting = 0) AND currency_tracking = 1"""
        )

    if "quantity_tracking" in columns:
        frappe.db.sql(
            """UPDATE `tabManagement Account`
               SET quantity_accounting = quantity_tracking
               WHERE (quantity_accounting IS NULL OR quantity_accounting = 0) AND quantity_tracking = 1"""
        )
