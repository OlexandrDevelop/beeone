# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The accounting flags only where they mean something (T-2535, docs/бухоблік/проводки-документів.md, А1б п. 6).

The sync of `beeone_app/ledger/custom/*.json` creates and updates Custom Fields but never deletes them, so the fields
removed from the files are deleted here: «Відображати в управлінському обліку» of the documents that write no management
register, both flags of the documents without entries. Only the Custom Field records go: the columns and their values stay
in the tables of the documents (a deleted Custom Field drops no column), nothing is reposted. Running it again finds
nothing to delete.
"""

import frappe

REMOVED = {
    "Tax Invoice": ("reflect_in_management",),
    "Tax Invoice Adjustment": ("reflect_in_management",),
    "Incoming Tax Invoice": ("reflect_in_management",),
    "POS Receipt": ("reflect_in_ledger", "reflect_in_management"),
    "Time Sheet Entry": ("reflect_in_ledger", "reflect_in_management"),
    "Piecework Order": ("reflect_in_ledger", "reflect_in_management"),
    "Payroll Statement": ("reflect_in_ledger", "reflect_in_management"),
}


def execute():
    for doctype, fieldnames in REMOVED.items():
        names = frappe.get_all(
            "Custom Field", filters={"dt": doctype, "fieldname": ["in", list(fieldnames)]}, pluck="name"
        )
        for name in names:
            frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
        if names:
            frappe.clear_cache(doctype=doctype)
