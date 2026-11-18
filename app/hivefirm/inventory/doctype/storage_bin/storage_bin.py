# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Storage Bin catalog (SKL-002).

Hierarchical catalog of warehouse bins owned by a warehouse (docs/склад/комірки.md).
Field behaviour is SKL-003, choice restrictions and checks on save are SKL-004 (storage_bin_form.py).
"""

import frappe
from frappe import _
from frappe.utils import cint

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.inventory.doctype.storage_bin import storage_bin_form as form


class StorageBin(HiveFirmCatalog):
    def autoname(self):
        self.assign_code()
        form.check_code_unique(self)
        self.name = self.code

    def before_insert(self):
        self.assign_code()

    def assign_code(self):
        if self.code:
            return
        top = frappe.db.sql(
            """select max(code) from "tabStorage Bin" where code ~ '^[0-9]+$'"""
        )[0][0]
        self.code = f"{int(top or 0) + 1:08d}"

    def validate(self):
        super().validate()
        form.validate_storage_bin(self)

    def on_update(self):
        form.enforce_single_default(self)
        form.cascade_deletion_mark(self)

    def validate_higher_perm_levels(self):
        """Frappe silently resets fields above permlevel 0; an attempt to change the mark is an error."""
        if not (self.flags.ignore_permissions or frappe.flags.in_install or frappe.session.user == "Administrator"):
            previous = 0 if self.is_new() else cint(frappe.db.get_value(self.doctype, self.name, "deletion_mark"))
            if cint(self.deletion_mark) != previous and 1 not in self.get_permlevel_access("write"):
                frappe.throw(
                    _("Позначити комірку на видалення може лише Керівник"), frappe.PermissionError
                )
        super().validate_higher_perm_levels()
