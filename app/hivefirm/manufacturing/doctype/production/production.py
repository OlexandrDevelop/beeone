# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Production document (VYR-007): structure and numbering.

Calculation, checks, state commands and register movements are added by later tasks.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ВИР"


class Production(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        from hivefirm.manufacturing.doctype.production.production_costs import calculate

        calculate(self)

    def make_movements(self):
        from hivefirm.manufacturing.doctype.production.production_movements import make_movements

        return make_movements(self)
