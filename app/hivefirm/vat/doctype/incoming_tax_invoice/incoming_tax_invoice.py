# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Incoming Tax Invoice document (PDV-006): structure and numbering.

Checks (PDV-016), the credit movements and postings (PDV-017) are added by later tasks.
"""

import frappe
from frappe import _

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ВПН"

# «Складений» field `purchase_document` of docs/пдв/вхідна-податкова-накладна.md; Additional Expenses is added
# together with its DocType
PURCHASE_DOCUMENT_TYPES = ("Purchase Receipt", "Expense Report", "Bank Payment", "Cash Payment")


class IncomingTaxInvoice(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_conditional_mandatory()
        document_type = self.get("purchase_document_type")
        if document_type and document_type not in PURCHASE_DOCUMENT_TYPES:
            frappe.throw(
                _("Тип документа „{0}“ недопустимий для поля „{1}“").format(document_type, _("Purchase Document"))
            )

    def check_conditional_mandatory(self):
        """The platform does not enforce `mandatory_depends_on` on the server, so the conditions are checked here."""
        required = ()
        if self.operation_kind == "adjustment":
            required = ("source_invoice_number",)
        if self.credit_kind == "pro_rata":
            required += ("credit_share",)
        missing = [self.meta.get_label(name) for name in required if self.get(name) in (None, "")]
        if missing:
            frappe.throw(
                _("Не заповнено обов'язкові поля: {0}").format(", ".join(_(label) for label in missing)),
                frappe.MandatoryError,
            )
