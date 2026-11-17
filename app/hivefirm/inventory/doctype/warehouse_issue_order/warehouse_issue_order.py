# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Warehouse Issue Order document, «Видатковий ордер зі складу» (SKL-067): structure, numbering, rights.

Header and row behavior, checks and posting are added by SKL-068…SKL-072.
"""

import frappe
from frappe import _

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ВО"
BASIS_DOCUMENT_TYPES = ("Sales Shipment", "Stock Transfer", "Supplier Return", "Stock Write-off")


class WarehouseIssueOrder(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        if self.basis_document_type and self.basis_document_type not in BASIS_DOCUMENT_TYPES:
            frappe.throw(
                _("Basis document type {0} is not allowed").format(self.basis_document_type),
                frappe.ValidationError,
            )
