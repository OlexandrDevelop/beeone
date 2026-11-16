# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Shift (ROZ-004): cash register shift; not posted, no movements.

Single source of truth: docs/роздріб/зміна.md.
Totals (ROZ-050), checks (ROZ-051…ROZ-059) belong to later tasks.
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ЗМ"


class POSShift(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
