# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Cash Transfer document, «Переміщення коштів» (GRO-018): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-245…GRO-253; the cashier's own cash boxes by GRO-251.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПК"


class CashTransfer(HiveFirmDocument):
    def autoname(self):
        # default rule: ПК-2026-00001, the counter restarts every year
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        from hivefirm.purchases.purchase_documents_movements import cash_transfer_movements

        return cash_transfer_movements(self)
