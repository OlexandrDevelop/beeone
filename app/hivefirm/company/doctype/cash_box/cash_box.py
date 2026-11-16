# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cash Box (Каси) catalog (KOM-007)."""

import frappe
from frappe import _
from hivefirm.company.utils import next_code
from hivefirm.core.catalog import HiveFirmCatalog


class CashBox(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    def validate_higher_perm_levels(self):
        """A change of deletion_mark by a user without permlevel 1 write access is a permission error."""
        if (
            not self.flags.ignore_permissions
            and not frappe.flags.in_install
            and frappe.session.user != "Administrator"
            and 1 not in self.get_permlevel_access("write")
        ):
            current = int(self.get("deletion_mark") or 0)
            stored = 0 if self.is_new() else int(frappe.db.get_value(self.doctype, self.name, "deletion_mark") or 0)
            if current != stored:
                frappe.throw(_("Not permitted to change Deletion Mark"), frappe.PermissionError)
        super().validate_higher_perm_levels()
