# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Migrate Vehicle records created without the 'АВ' prefix (T-2306)."""

import frappe


def execute():
    if not frappe.db.table_exists("Vehicle"):
        return

    vehicles = frappe.db.sql(
        """SELECT name, code FROM `tabVehicle` WHERE code NOT LIKE 'АВ%' OR name NOT LIKE 'АВ%'""",
        as_dict=True,
    )
    for v in vehicles:
        old_name = v.name
        raw_code = (v.code or old_name).lstrip("АВ")
        new_code = f"АВ{raw_code.zfill(7)}"
        if old_name != new_code:
            if not frappe.db.exists("Vehicle", new_code):
                frappe.rename_doc("Vehicle", old_name, new_code, force=True)
            frappe.db.set_value("Vehicle", new_code, "code", new_code)
        elif v.code != new_code:
            frappe.db.set_value("Vehicle", old_name, "code", new_code)
