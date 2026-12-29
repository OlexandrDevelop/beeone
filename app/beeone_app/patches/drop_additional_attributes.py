# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Patch: the additional attributes are removed from the product.

The DocTypes, their characteristic chart and the setting go away. A table is dropped only when it holds nothing a user
entered (the predefined empty sets do not count); a table with data stays in the database and is reported.
"""

import frappe

KIND = "Additional Attribute Kind"
TABLES = (  # children first
    "Object Attribute Value", "Item Variant Attribute", "Additional Attribute Item", "Additional Attribute Kind List Value",
    "Additional Attribute", KIND,
)


def execute():
    empty = [d for d in TABLES if frappe.db.table_exists(d) and not _user_rows(d)]
    if frappe.db.table_exists("Characteristic Chart") and frappe.db.exists("Characteristic Chart", {"chart_doctype": KIND}):
        frappe.delete_doc("Characteristic Chart", frappe.db.get_value("Characteristic Chart", {"chart_doctype": KIND}),
                          force=True, ignore_permissions=True)
    for doctype in TABLES:
        for name in frappe.get_all("Custom Field", {"dt": doctype}, pluck="name"):
            frappe.delete_doc("Custom Field", name, force=True, ignore_permissions=True)
        frappe.delete_doc("DocType", doctype, force=True, ignore_missing=True, ignore_permissions=True)
    for doctype in TABLES:
        if doctype in empty:
            frappe.db.sql_ddl(f"drop table if exists `tab{doctype}`")
        elif frappe.db.table_exists(doctype):
            print(f"`tab{doctype}` is kept, it has data")
    frappe.db.delete("Singles", {"doctype": "BeeOne Settings", "field": "use_additional_attributes"})
    frappe.clear_cache()


def _user_rows(doctype):
    if doctype == "Additional Attribute":
        return frappe.db.sql("select count(*) from `tabAdditional Attribute` where coalesce(predefined, 0) = 0")[0][0]
    return frappe.db.sql(f"select count(*) from `tab{doctype}`")[0][0]
