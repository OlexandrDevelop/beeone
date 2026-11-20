# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Asset Revaluation document, «Переоцінка майна» (MAI-056): structure, numbering, rights.

Header behavior, the A1 recalculation, checks and movements are not implemented here.
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Asset Revaluation"
DEFAULT_PREFIX = "ПМ"


class AssetRevaluation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
