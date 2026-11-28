"""ROZ-306 / ROZ-307.1: additive schema only; preserve identities, secrets and references.

No serial-number deduplication or provider conversion: existing conflicts remain intact
for explicit resolution. reload_doc is repeatable on populated PostgreSQL.
"""
import frappe


def execute():
    frappe.reload_doc("retail", "doctype", "fiscal_device_setting", force=True)
    frappe.reload_doc("retail", "doctype", "pos_agent", force=True)
