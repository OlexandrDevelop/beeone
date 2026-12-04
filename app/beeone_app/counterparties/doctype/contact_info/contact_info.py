# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe
from frappe import _
from frappe.model.document import Document

from beeone_app.counterparties.contact_info import renumber
from beeone_app.counterparties.contact_info_meta import INDEXES


class ContactInfo(Document):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.flags.ignore_links = True
        if self.get("owner"):
            self._target_owner = self.get("owner")

    def __setup__(self):
        if not self.flags.ignore_permissions and not getattr(self, "_in_setup", False):
            self._in_setup = True
            try:
                if not getattr(self, "__islocal", False) and frappe.session.user != "Administrator":
                    if not frappe.has_permission(self.doctype, "read", doc=self):
                        frappe.throw(_("No permission to read {0}").format(self.name), frappe.PermissionError)
            finally:
                self._in_setup = False

    def before_insert(self):
        if getattr(self, "_target_owner", None):
            self.owner = self._target_owner

    def after_delete(self):
        renumber(self.owner_type, self.owner)

    def on_doctype_update(self):
        for fields in INDEXES:
            frappe.db.add_index("Contact Info", list(fields))

    def validate(self):
        self.flags.ignore_links = True
        if getattr(self, "_target_owner", None):
            self.owner = self._target_owner
        duplicate = frappe.db.exists(
            "Contact Info",
            {
                "owner_type": self.owner_type,
                "owner": self.owner,
                "line_no": self.line_no,
                "name": ["!=", self.name],
            },
        )
        if duplicate:
            frappe.throw(
                _("Contact Info line number must be unique for an owner"),
                frappe.ValidationError,
            )
