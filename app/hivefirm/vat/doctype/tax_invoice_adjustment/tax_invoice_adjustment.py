# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Tax Invoice Adjustment document (PDV-007): structure and numbering.

Filling from the invoice, checks, totals, movements, postings and ERPN exchange are added by later tasks.
"""

import frappe
from frappe import _

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "РК"

# «Складений» field `base_document` of docs/пдв/розрахунок-коригування.md; Debt Adjustment is added
# together with its DocType
BASE_DOCUMENT_TYPES = ("Customer Return", "Sales Shipment", "Service Act", "Debt Adjustment")


class TaxInvoiceAdjustment(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_conditional_mandatory()
        document_type = self.get("base_document_type")
        if document_type and document_type not in BASE_DOCUMENT_TYPES:
            frappe.throw(
                _("Тип документа „{0}“ недопустимий для поля „{1}“").format(document_type, _("Base Document"))
            )

    def check_conditional_mandatory(self):
        """The platform does not enforce `mandatory_depends_on` on the server, so the conditions are checked here."""
        required = ()
        if self.adjustment_reason in ("return", "price_change"):
            required = ("base_document",)
        elif self.adjustment_reason == "other":
            required = ("comment",)
        missing = [self.meta.get_label(name) for name in required if not self.get(name)]
        if missing:
            frappe.throw(
                _("Не заповнено обов'язкові поля: {0}").format(", ".join(_(label) for label in missing)),
                frappe.MandatoryError,
            )
