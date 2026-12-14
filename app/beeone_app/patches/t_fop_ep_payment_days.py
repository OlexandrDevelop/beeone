# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Patch (T-2884): the payment term of the single tax declaration of the FOP and the budget codes of the levy and ESV.

The sync of the predefined Report Kinds never rewrites a value the user changed, so the empty `payment_days` of `ep_fop`
is set here to 10 days after the filing term (ПКУ п. 57.1, п. 295.3), and the empty `budget_code` of the Tax Kinds
`military_levy` (11011000) and `ssc` (71040000) is filled. A value already set (by the user) is kept; a repeated run
changes nothing.
"""

import frappe

BUDGET_CODES = {"military_levy": "11011000", "ssc": "71040000"}


def execute():
    if frappe.db.table_exists("Report Kind"):
        name = frappe.db.get_value("Report Kind", {"code": "ep_fop"}, "name")
        if name and frappe.db.get_value("Report Kind", name, "payment_days") in (None, 0, ""):
            frappe.db.set_value("Report Kind", name, "payment_days", 10, update_modified=False)
    if frappe.db.table_exists("Tax Kind"):
        for code, budget_code in BUDGET_CODES.items():
            name = frappe.db.get_value("Tax Kind", {"code": code}, "name")
            if name and not frappe.db.get_value("Tax Kind", name, "budget_code"):
                frappe.db.set_value("Tax Kind", name, "budget_code", budget_code, update_modified=False)
