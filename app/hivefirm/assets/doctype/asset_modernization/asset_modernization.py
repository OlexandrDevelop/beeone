# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Asset Modernization document, «Модернізація майна» (MAI-052): structure, numbering, rights.

Header behavior, checks and movements are not implemented here (MAI-053, MAI-054).
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Asset Modernization"
DEFAULT_PREFIX = "МД"


class AssetModernization(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
