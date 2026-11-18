# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Depreciation document, «Нарахування амортизації» (MAI-006): structure, numbering, rights.

Header and row behavior, checks and posting are not implemented here.
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "НА"


class Depreciation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
