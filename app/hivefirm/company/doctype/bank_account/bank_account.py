# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Bank Account (Банківські рахунки) catalog with a dynamic owner (KOM-008)."""

import frappe
from frappe import _
from hivefirm.company.utils import next_code
from hivefirm.core.catalog import HiveFirmCatalog

OWNER_DOCTYPES = {"organization": "Organization", "counterparty": "Counterparty"}


class BankAccount(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    def before_validate(self):
        self.set_owner_doctype()

    def _validate_links(self):
        # on insert Frappe checks links before before_validate, and the Dynamic Link needs owner_doctype
        self.set_owner_doctype()
        super()._validate_links()

    def set_user_and_timestamp(self):
        # the business field `owner` shares its name with Frappe's creator column, which core overwrites on insert
        owner = self.owner
        super().set_user_and_timestamp()
        self.owner = owner

    def set(self, key, value, *args, **kwargs):
        # frappe.copy_doc clears Frappe's creator column `owner`; here it is the business owner, which docs
        # require to be copied from the original, so the clearing of a filled owner on a new copy is ignored
        if key == "owner" and value is None and self.get("__islocal") and self.get("owner") and self.get("owner_type"):
            return
        super().set(key, value, *args, **kwargs)

    def set_owner_doctype(self):
        self.owner_doctype = OWNER_DOCTYPES.get(self.owner_type)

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
