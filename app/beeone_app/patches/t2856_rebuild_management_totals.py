import frappe

"""Rebuild the totals of «Management Entry» from its entries (T-2856).

The patches T-2838…T-2843 and the move of the capital entries from 60 to 45 (T-2842) changed the entries, but called
`registers.totals.rebuild_totals`, which does nothing for a register with `totals_doctype`. The «Management Totals» stayed
as they were and no longer matched the entries (a demo reset then failed on the references to the totals). The totals are
rebuilt here unconditionally, with the key mapping of live posting; a repeated run gives the same rows.
"""


def execute():
    from frappe.beeone import accounting_totals

    if frappe.db.exists("Register", "Management Entry") and frappe.db.table_exists("Management Totals"):
        accounting_totals.rebuild("Management Entry")
