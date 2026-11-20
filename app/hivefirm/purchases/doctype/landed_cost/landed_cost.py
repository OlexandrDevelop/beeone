# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Landed Cost document (ZAK-008): structure and numbering.

Totals, allocation (A13), checks, posting and register movements are added by later tasks.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ДВ"


class LandedCost(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        from hivefirm.purchases.doctype.landed_cost import landed_cost_form

        landed_cost_form.prepare(self)

    def make_movements(self):
        from hivefirm.purchases.purchase_documents_movements import landed_cost_movements

        return landed_cost_movements(self)
