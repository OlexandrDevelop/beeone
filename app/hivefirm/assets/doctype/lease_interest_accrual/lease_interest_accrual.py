# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Lease Interest Accrual document, «Нарахування за фінансовою орендою» (MAI-032): structure, numbering, rights.

Field reactions, checks and posting are not implemented here.
Source: docs/майно/нарахування-за-фінансовою-орендою.md (Нумерація і дата; Поля шапки; Права).
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DOCTYPE = "Lease Interest Accrual"
DEFAULT_PREFIX = "НЛ"


class LeaseInterestAccrual(HiveFirmDocument):
    def autoname(self):
        # default rule: НЛ-2026-00001, the counter restarts every year per organization
        self.name = name_for(self, DEFAULT_PREFIX)
