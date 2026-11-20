# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Leased Asset Return document, «Повернення орендованого майна» (MAI-024): structure, numbering, rights.

Header behavior, checks and movements are not implemented here.
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Leased Asset Return"
DEFAULT_PREFIX = "ПО"


class LeasedAssetReturn(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
