# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Warehouse Receipt Order document, «Прибутковий ордер на склад» (SKL-059): structure, numbering, rights.

Header and row behavior, checks and posting are added by SKL-060…SKL-064; the checks on save and posting are SKL-062.
SKL-061: «Очікувалось» (expected_qty) is read-only and is recalculated by the server at every save.
"""

import frappe
from frappe import _

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПО"
BASIS_DOCUMENT_TYPES = ("Purchase Receipt", "Stock Transfer", "Customer Return", "Stock Surplus")


class WarehouseReceiptOrder(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        if self.basis_doctype and self.basis_doctype not in BASIS_DOCUMENT_TYPES:
            frappe.throw(
                _("Basis document type {0} is not allowed").format(self.basis_doctype),
                frappe.ValidationError,
            )

        if self.docstatus != 1:
            # a posted order has already closed its own part of the expected remainder: its figures stay as they were
            from hivefirm.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order_form import (
                recalculate_all_expected,
            )

            recalculate_all_expected(self)

        from hivefirm.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order_form import check_save

        check_save(self)

    def before_submit(self):
        from hivefirm.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order_form import check_post

        check_post(self)

    def before_cancel(self):
        from hivefirm.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order_form import check_period

        errors = []
        check_period(self, errors)
        if errors:
            frappe.throw("<br>".join(errors), frappe.ValidationError)
