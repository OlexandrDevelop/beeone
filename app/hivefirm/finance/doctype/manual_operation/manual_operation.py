# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Manual Operation document, «Операція (ручна)» (FIN-009): structure, numbering, rights.

Field reactions, checks and posting are added by FIN-470…FIN-477.
"""

from frappe.utils import flt

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ОП"


class ManualOperation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        # total_amount = Σ |amount| of the entries (docs/фінанси/операція.md, «Підсумки документа»)
        self.total_amount = flt(sum(abs(flt(row.amount)) for row in self.get("entries") or []), 2)
