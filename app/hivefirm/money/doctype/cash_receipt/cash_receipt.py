# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Cash Receipt document, «Надходження в касу» (GRO-010): structure, numbering, rights.

Field behaviour, checks, movements and the cashier's own-box restriction are added by GRO-102…GRO-113.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПКО"


class CashReceipt(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        return {}
