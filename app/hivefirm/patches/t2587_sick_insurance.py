"""Preserve old manually entered service; additive schema, no benefit recalculation."""

import frappe


def execute():
    # A conflicting local field must be resolved explicitly; never coerce/truncate its data.
    for parent, name, kind in (
        ("Sick Leave", "insurance_manual", "Check"),
        ("Sick Leave", "insurance_initialized", "Check"),
        ("Individual", "insurance_prior_years", "Int"),
        ("Individual", "sick_benefits", "Table"),
    ):
        existing = frappe.db.get_value("DocField", {"parent": parent, "fieldname": name}, "fieldtype")
        custom = frappe.db.get_value("Custom Field", {"dt": parent, "fieldname": name}, "name")
        if (existing and existing != kind) or custom:
            frappe.throw("T-2587 conflicting insurance field: " + parent + "." + name)
    frappe.reload_doc("payroll", "doctype", "individual_sick_benefit", force=True)
    frappe.reload_doc("payroll", "doctype", "individual", force=True)
    frappe.reload_doc("payroll", "doctype", "sick_leave", force=True)
    frappe.db.sql("""update `tabSick Leave`
        set insurance_manual = 1, insurance_initialized = 1
        where coalesce(insurance_initialized, 0) = 0""")
