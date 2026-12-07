# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2738: the predefined kind «ЄСВ роботодавця за осіб з інвалідністю» and the table «Утримання і внески» of the
existing personnel orders (filled from the order, as on save)."""

import frappe


def execute():
    from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds

    ensure_predefined_kinds()
    from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import refill_withholdings

    for name in frappe.get_all("Hire Transfer Dismissal", filters={"docstatus": ["<", 2],
            "operation_kind": ["!=", "dismissal"]}, pluck="name"):
        refill_withholdings(name)
