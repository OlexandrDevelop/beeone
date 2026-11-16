# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Supplier Invoice for Payment document (ZAK-009): structure and numbering.

Totals, checks and payment calendar movements are added by later tasks.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "РП"


class SupplierInvoiceforPayment(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user


# Frappe looks the class up by the DocType name without spaces («for» in lower case).
SupplierInvoiceForPayment = SupplierInvoiceforPayment
