# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Special Wear Writeoff document, «Списання спецодягу з експлуатації» (MAI-045): structure, numbering, rights.

Header behavior, checks, lot allocation and movements are not implemented here.
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Special Wear Writeoff"
DEFAULT_PREFIX = "СС"


class SpecialWearWriteoff(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
