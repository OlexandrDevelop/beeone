# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3041: the predefined kind «Премія до святкових і ювілейних дат» is left out of the average pay of a vacation
(ПКМУ № 100, п. 3: разові виплати). Additive and idempotent: sets `average_excluded` on the predefined kind where it is 0;
a user kind and the kinds already set are not touched."""

import frappe


def execute():
    if frappe.db.exists("Earning Deduction Kind", {"name": "holiday_bonus", "is_predefined": 1, "average_excluded": 0}):
        frappe.db.set_value("Earning Deduction Kind", "holiday_bonus", "average_excluded", 1, update_modified=False)
