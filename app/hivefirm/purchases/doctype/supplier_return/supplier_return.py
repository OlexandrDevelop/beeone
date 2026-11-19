# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Supplier Return document (ZAK-039): structure and numbering.

Checks, totals, posting and register movements are added by later tasks (ZAK-040).
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ВП"


class SupplierReturn(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        from hivefirm.purchases.doctype.supplier_return.supplier_return_movements import make_movements

        return make_movements(self)
