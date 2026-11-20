# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Leased Asset Receipt document, «Отримання майна в оренду» (MAI-019): structure, numbering, rights.

Header behavior, checks and movements are not implemented here (MAI-020, MAI-021).
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Leased Asset Receipt"
DEFAULT_PREFIX = "ОО"


class LeasedAssetReceipt(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
