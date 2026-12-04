# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Bank (Банки) catalog — classifier of banks by MFO (KOM-003)."""

import frappe
from frappe import _
from beeone_app.core.catalog import HiveFirmCatalog


class Bank(HiveFirmCatalog):
    def validate_higher_perm_levels(self):
        """Frappe silently resets fields of a higher permlevel; for deletion_mark a change
        by a user without access to permlevel 1 is a permission error (docs: only Адміністратор)."""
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
