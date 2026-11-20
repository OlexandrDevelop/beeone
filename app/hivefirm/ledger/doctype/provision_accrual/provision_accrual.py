# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Provision Accrual document, «Нарахування резервів» (BUH-218): structure, numbering, rights.

Field reactions, checks, the «Заповнити» command and posting are not implemented here.
Source: docs/бухоблік/нарахування-резервів.md (Види операцій; Нумерація і дата; Поля шапки; Табличні частини; Права).
"""

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "НР"


class ProvisionAccrual(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
