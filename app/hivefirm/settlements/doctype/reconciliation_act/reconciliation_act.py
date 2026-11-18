# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Reconciliation Act document (VZR-005): structure and numbering.

Not posted: it writes no register movements. Filling, totals, checks and state
transitions are added by later tasks.
"""

from frappe.utils import formatdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "АЗВ"


class ReconciliationAct(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def get_title(self):
        return f"Акт звірки {self.name} від {formatdate(self.posting_date, 'dd.mm.yyyy')}"
