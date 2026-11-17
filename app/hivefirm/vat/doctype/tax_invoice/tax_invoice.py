# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Tax Invoice document (PDV-005): structure and numbering.

Number rules (PDV-010), checks (PDV-012), calculation, movements and ERPN exchange are added by later tasks.
"""

import frappe
from frappe import _

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПДВН"

# «Складений» fields of docs/пдв/податкова-накладна.md; the commission agent report and the retail sales report
# are added together with their DocTypes
BASE_DOCUMENT_TYPES = ("Sales Shipment", "Service Act", "Bank Receipt", "Cash Receipt")
SUMMARY_DOCUMENT_TYPES = ("Sales Shipment", "Service Act")


def _check(document_type, allowed, label):
    if document_type and document_type not in allowed:
        frappe.throw(_("Тип документа „{0}“ недопустимий для поля „{1}“").format(document_type, _(label)))


ORDINARY_REQUIRED = (
    "counterparty", "contract", "first_event_kind", "base_document", "buyer_tin", "buyer_name",
)


class TaxInvoice(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_conditional_mandatory()
        _check(self.get("base_document_type"), BASE_DOCUMENT_TYPES, "Base Document Type")
        for row in self.get("items") or []:
            _check(row.get("event_document_type"), BASE_DOCUMENT_TYPES, "Event Document Type")
        for row in self.get("bases") or []:
            _check(row.get("document_type"), SUMMARY_DOCUMENT_TYPES, "Document Type")

    def check_conditional_mandatory(self):
        """The platform does not enforce `mandatory_depends_on` on the server, so the conditions are checked here."""
        required = ()
        if self.tax_invoice_kind == "ordinary":
            required = ORDINARY_REQUIRED
        elif self.tax_invoice_kind == "summary":
            required = ("no_invoice_reason",)
        missing = [self.meta.get_label(name) for name in required if not self.get(name)]
        if missing:
            frappe.throw(
                _("Не заповнено обов'язкові поля: {0}").format(", ".join(_(label) for label in missing)),
                frappe.MandatoryError,
            )
