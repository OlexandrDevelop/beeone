# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2597: the minimum wage top-up kinds and the ст. 3-1 exclusions of the predefined kinds (нарахування-зарплати.md).

Additive and idempotent: missing kinds are created, existing kinds keep their names and references; only the new flag
`min_wage_excluded` of the recognized predefined accrual kinds is set, in place and without touching posted documents."""

import frappe

# code: (calc_method, taxable and in the SSC base required)
KINDS = {"min_wage_topup": ("fixed", True), "holiday_bonus": ("manual", False)}


def execute():
    from beeone_app.payroll.setup.earning_kinds import MIN_WAGE_EXCLUDED, ensure_predefined_kinds

    # Fail before changing data if a code is already used for an incompatible kind.
    for code, (method, taxed) in KINDS.items():
        row = frappe.db.get_value(
            "Earning Deduction Kind", code, ["earning_class", "calc_method", "is_taxable", "in_ssc_base"], as_dict=True
        )
        if row and (
            row.earning_class != "accrual" or row.calc_method != method or (taxed and not (row.is_taxable and row.in_ssc_base))
        ):
            frappe.throw(f"T-2597: conflicting earning kind {code}; existing data was preserved")
    frappe.db.sql('UPDATE "tabEarning Deduction Kind" SET min_wage_excluded = 0 WHERE min_wage_excluded IS NULL')
    for name in frappe.get_all(
        "Earning Deduction Kind",
        filters={
            "name": ("in", MIN_WAGE_EXCLUDED),
            "is_predefined": 1,
            "earning_class": "accrual",
            "min_wage_excluded": 0,
        },
        pluck="name",
    ):
        frappe.db.set_value("Earning Deduction Kind", name, "min_wage_excluded", 1, update_modified=False)
    if any(not frappe.db.exists("Earning Deduction Kind", code) for code in KINDS):
        ensure_predefined_kinds()
