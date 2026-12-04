# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""T-2547: the indexation of the salary — the kind «Індексація зарплати» gets the method «Індексація» (taxable, in the
ЄСВ base), the predefined kinds are ensured; the living wage and the minimum wage of 2025 (the history of 1С)."""

import frappe

PARAMETERS_2025 = (
    ("living_wage", 3028, "Закон про Держбюджет-2025"),
    ("min_wage", 8000, "Закон про Держбюджет-2025"),
)


def execute():
    from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds

    if frappe.db.exists("Earning Deduction Kind", "indexation"):
        frappe.db.set_value("Earning Deduction Kind", "indexation",
                            {"calc_method": "indexation", "is_taxable": 1, "in_ssc_base": 1}, update_modified=False)
    else:
        ensure_predefined_kinds()
    if not frappe.db.exists("DocType", "Tax Parameter"):
        return
    for parameter, value, comment in PARAMETERS_2025:
        if frappe.db.exists("Tax Parameter", {"parameter": parameter, "valid_from": "2025-01-01"}):
            continue
        doc = frappe.get_doc({"doctype": "Tax Parameter", "parameter": parameter, "valid_from": "2025-01-01",
                              "value": value, "comment": comment})
        doc.flags.ignore_permissions = True
        doc.insert()
