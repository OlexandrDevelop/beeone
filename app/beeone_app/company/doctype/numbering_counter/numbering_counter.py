# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Numbering Counter: the last number taken for a (rule, period) pair (KOM-168).

A service DocType: rows are created and changed only by beeone_app.company.numbering under a row lock.
"""

import frappe
from frappe import _
from frappe.model.document import Document


class NumberingCounter(Document):
    def validate(self):
        # created by code only; a form or API insert is refused
        if not self.flags.from_numbering:
            frappe.throw(_("Numbering counters are maintained by the system"), frappe.PermissionError)
