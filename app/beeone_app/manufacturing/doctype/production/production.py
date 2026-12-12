# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Production document (VYR-007): structure and numbering.

Calculation, checks, state commands and register movements are added by later tasks.
"""

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ВИР"


class Production(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        from beeone_app.manufacturing import operations

        operations.renumber_product_rows(self)
        operations.autofill(self)
        operations.process(self)
        from beeone_app.manufacturing.doctype.production.production_costs import calculate

        calculate(self)

    def make_movements(self):
        from beeone_app.manufacturing.doctype.production.production_movements import make_movements

        return make_movements(self)
