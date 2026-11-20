# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Vacation Reserve Inventory document, «Інвентаризація резерву відпусток» (ZAR-096): structure,
numbering, rights.

Header behavior, the totals, checks and movements are not implemented here (docs/зарплата/інвентаризація-резерву-відпусток.md).
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Vacation Reserve Inventory"
DEFAULT_PREFIX = "ІР"


class VacationReserveInventory(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
