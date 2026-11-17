# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Bank Receipt document, «Надходження на рахунок» (GRO-012): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-140…GRO-153.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "НР"


class BankReceipt(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        return {}
