# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Signed Document: journal of submitted reports and receipts (ZVT-020).

Single source of truth: docs/звітність/журнал-поданих-звітів.md. This module holds the structure and numbering;
creation by the «Підписати» command, receipt checks, status transitions and the ban on deletion belong to later tasks.
"""

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ПЗ"


class SignedDocument(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
