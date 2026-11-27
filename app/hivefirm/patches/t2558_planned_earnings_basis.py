# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2558: the posted personnel orders become the basis of their Planned Earnings — the «Оклад» of a hire / transfer
gets its document, a dismissal stops the earnings in force from the next day (as the posting does from now on)."""

import frappe


def execute():
    if not frappe.db.has_column("Planned Earnings", "basis_document"):
        return
    names = frappe.get_all(
        "Hire Transfer Dismissal", filters={"docstatus": 1}, pluck="name", order_by="posting_date, posting_time, creation"
    )
    for name in names:
        frappe.get_doc("Hire Transfer Dismissal", name).record_planned()
