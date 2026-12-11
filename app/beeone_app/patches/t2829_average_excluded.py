# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2829: the flag «Не враховувати в середньому» (`average_excluded`) of the earning kinds (види-нарахувань-і-утримань.md).

Additive and idempotent: the new column gets 0 where it is empty, then the flag is set on the recognized predefined accrual
kinds (benefits, compensation, severance pay — ПКМУ № 100, п. 3). Names, references and posted documents are not touched;
a flag already set (or cleared by hand on a user kind) is kept."""

import frappe


def execute():
    from beeone_app.payroll.setup.earning_kinds import AVERAGE_EXCLUDED

    if not frappe.db.has_column("Earning Deduction Kind", "average_excluded"):
        frappe.reload_doc("payroll", "doctype", "earning_deduction_kind")
    frappe.db.sql('UPDATE "tabEarning Deduction Kind" SET average_excluded = 0 WHERE average_excluded IS NULL')
    for name in frappe.get_all(
        "Earning Deduction Kind",
        filters={"name": ("in", AVERAGE_EXCLUDED), "is_predefined": 1, "earning_class": "accrual", "average_excluded": 0},
        pluck="name",
    ):
        frappe.db.set_value("Earning Deduction Kind", name, "average_excluded", 1, update_modified=False)
