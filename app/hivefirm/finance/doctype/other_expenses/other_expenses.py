# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Other Expenses document, «Інші витрати» (FIN-007): structure, numbering, rights.

Defaults, checks, sums and movements are added by FIN-400…FIN-414.
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ІВ"


class OtherExpenses(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def make_movements(self):
        return {}
