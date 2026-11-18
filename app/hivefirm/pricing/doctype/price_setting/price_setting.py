# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for DocType Price Setting (CIN-006): the HiveFirm document «Встановлення цін».

Structure only: numbering, author, row numbers and the row counter. The old price and copying (CIN-013),
write and posting checks (CIN-014) and the register movements (CIN-015) are separate tasks.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ВЦ"
TABLES = {"own_prices": "prices", "counterparty_prices": "counterparty_prices"}


class PriceSetting(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.number_rows()
        self.recount()

    def number_rows(self):
        for table in TABLES.values():
            for index, row in enumerate(self.get(table) or [], start=1):
                row.idx = index

    def recount(self):
        """rows_count = rows of the table of the operation kind."""
        table = TABLES.get(self.operation_kind)
        self.rows_count = len(self.get(table) or []) if table else 0
