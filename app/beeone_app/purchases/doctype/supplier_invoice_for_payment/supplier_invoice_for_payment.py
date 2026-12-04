# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Supplier Invoice for Payment document (ZAK-009): structure and numbering.

The payment calendar movement is in supplier_invoice_for_payment_movements.py (docs/закупівлі/рахунок-постачальника.md
«Рухи по регістрах»); checks are added by later tasks.
"""

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "РП"


class SupplierInvoiceforPayment(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        # docs: document_amount = Σ total, vat_amount = Σ vat_amount of the rows; the server recounts before saving
        rows = self.get("inventory") or []
        self.document_amount = sum(float(row.get("total") or 0) for row in rows)
        self.vat_amount = sum(float(row.get("vat_amount") or 0) for row in rows)

    def make_movements(self):
        from beeone_app.purchases.doctype.supplier_invoice_for_payment.supplier_invoice_for_payment_movements import (
            make_movements,
        )

        return make_movements(self)


# Frappe looks the class up by the DocType name without spaces («for» in lower case).
SupplierInvoiceForPayment = SupplierInvoiceforPayment
