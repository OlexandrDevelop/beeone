# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Supplier Return document (ZAK-039): structure and numbering.

Checks, totals, posting and register movements are added by later tasks (ZAK-040).
"""

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ВП"


class SupplierReturn(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        # docs: document_amount = Σ total, vat_amount = Σ vat_amount of the rows; the server recounts before saving
        if self.get("inventory"):
            from beeone_app.purchases import pricing

            for row in self.get("inventory"):
                if not row.get("total"):
                    pricing.count_vat(self, row)
            pricing.recalc_totals(self)

    def make_movements(self):
        from beeone_app.purchases.doctype.supplier_return.supplier_return_movements import make_movements

        from beeone_app.finance.management_documents import with_management

        return with_management(self, make_movements(self))
