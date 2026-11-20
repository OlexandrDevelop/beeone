# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Dividend Accrual document, «Нарахування дивідендів» (BUH-231): structure, numbering, rights.

Field reactions, checks and posting are not implemented here.
Source: docs/бухоблік/нарахування-дивідендів.md (Нумерація і дата; Поля шапки; Табличні частини; Права).
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ДВ"


class DividendAccrual(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
