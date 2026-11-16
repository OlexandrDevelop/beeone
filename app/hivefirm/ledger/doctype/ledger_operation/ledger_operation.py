# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Ledger Operation document, «Операція (бухгалтерська)» (BUH-008): structure, numbering, rights.

Field reactions, checks and posting are added by BUH-100…105.
"""

import frappe
from frappe.utils import flt

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "БО"


class LedgerOperation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.document_amount = flt(sum(flt(row.amount) for row in self.get("entries") or []), 2)
