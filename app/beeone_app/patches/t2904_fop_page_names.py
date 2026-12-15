# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Patch (T-2904): the pages «Доходи» and «Банк» of the FOP mode are routed as fop-income / fop-bank.

The pages were named fop_income / fop_bank, so the menu and the widgets (which point to fop-income / fop-bank) opened nothing.
The old Page records are deleted; the new ones are created from the page files on migrate. A repeated run changes nothing.
"""

import frappe

OLD_PAGES = ("fop_income", "fop_bank")


def execute():
    for name in OLD_PAGES:
        if frappe.db.exists("Page", name):
            frappe.delete_doc("Page", name, force=True, ignore_permissions=True)
