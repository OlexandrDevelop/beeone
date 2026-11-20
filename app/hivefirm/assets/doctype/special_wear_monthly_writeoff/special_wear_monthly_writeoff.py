# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Special Wear Monthly Writeoff document, «Списання вартості спецодягу за місяць» (MAI-048): structure, numbering, rights.

Header behavior, the calculation (А1), checks and movements are not implemented here.
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Special Wear Monthly Writeoff"
DEFAULT_PREFIX = "ВС"


class SpecialWearMonthlyWriteoff(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
