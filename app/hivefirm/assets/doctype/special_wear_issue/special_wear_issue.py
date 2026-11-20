# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Special Wear Issue document, «Передача спецодягу в експлуатацію» (MAI-037): structure, numbering, rights.

Header behavior, checks and movements are not implemented here.
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Special Wear Issue"
DEFAULT_PREFIX = "ПЕ"


class SpecialWearIssue(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
