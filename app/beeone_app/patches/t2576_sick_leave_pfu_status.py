# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2576: the state of the claim to the Pension Fund of the sick leaves posted before it existed (лікарняний.md, А8).

Only the posted documents without a state are filled, so the patch can run again and keeps a state set by hand."""

import frappe


def execute():
    frappe.reload_doc("payroll", "doctype", "sick_leave")
    frappe.db.sql(
        """update `tabSick Leave`
        set pfu_status = case when coalesce(fund_days, 0) > 0 then 'to_file' else 'not_needed' end
        where docstatus = 1 and coalesce(pfu_status, '') = ''"""
    )
