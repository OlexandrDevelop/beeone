# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Usage checks for the UOM catalog.

Other subsystems append callables to ``USAGE_SOURCES``; each takes a unit name
and returns True when posted documents or registers hold fractional quantities
in that unit. The registry is empty here and is replaced in tests.
"""

import frappe

USAGE_SOURCES: list = []


def fractional_quantity_exists(uom: str) -> bool:
    """True when any registered source reports fractional quantities in `uom`."""
    return any(source(uom) for source in USAGE_SOURCES)


def is_used(uom: str) -> bool:
    """True when any document, catalog row or price links to the unit."""
    for df in _link_fields():
        if df.parent == "UOM":
            continue
        table = df.parent
        if not frappe.db.table_exists(table):
            continue
        if not frappe.db.has_column(table, df.fieldname):
            continue
        if frappe.db.exists(table, {df.fieldname: uom}):
            return True
    return False


def _link_fields() -> list:
    fields = frappe.get_all(
        "DocField",
        filters={"fieldtype": "Link", "options": "UOM"},
        fields=["parent", "fieldname"],
    )
    fields += frappe.get_all(
        "Custom Field",
        filters={"fieldtype": "Link", "options": "UOM"},
        fields=["dt as parent", "fieldname"],
    )
    return fields
