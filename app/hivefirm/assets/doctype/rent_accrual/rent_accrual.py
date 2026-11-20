# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Rent Accrual document, «Нарахування оренди» (MAI-027): structure, numbering, rights.

Field reactions, the A1 calculation, checks and posting are not implemented here.
Source: docs/майно/нарахування-оренди.md (Нумерація і дата; Поля шапки; Табличні частини; Права).
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "НО"


class RentAccrual(HiveFirmDocument):
    def autoname(self):
        # default rule: НО-2026-00001, the counter restarts every year per organization
        self.name = name_for(self, DEFAULT_PREFIX)
