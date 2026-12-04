# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Cash Movement (ROZ-008): service deposit / withdrawal of a POS register, structure, numbering, rights.

Single source of truth: docs/роздріб/службове-внесення-видача.md.
Checks, fiscalization, movements and the automatic collection documents belong to later tasks (ROZ-130…ROZ-142).
"""

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.retail.doctype.pos_cash_movement import pos_cash_movement_movements

DEFAULT_PREFIX = "СВ"


class POSCashMovement(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def before_validate(self):
        if not self.operation_kind:
            self.operation_kind = "service_in"
        if not self.counterparty_kind:
            self.counterparty_kind = "cash_box"
        if not self.receipt_status:
            self.receipt_status = "draft"

    def make_movements(self):
        return pos_cash_movement_movements.collect(self)

    def check_balances(self):
        pos_cash_movement_movements.check_balances(self, self._collect_movements())
