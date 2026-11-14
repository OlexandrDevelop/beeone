# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe
from frappe import _
from frappe.model.document import Document

from hivefirm.counterparties.contact_info_meta import INDEXES


class ContactInfo(Document):
    def on_doctype_update(self):
        for fields in INDEXES:
            frappe.db.add_index("Contact Info", list(fields))

    def validate(self):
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
