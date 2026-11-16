# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Bank Payment document, «Списання з рахунку» (GRO-013): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-160…GRO-174.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "СР"


class BankPayment(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def _set_defaults(self):
        # the first option of a Select is put into an empty value; for the mandatory column «Вид розрахунку з
        # бюджетом» this would silently choose «Єдиний податок», so an empty value stays empty and fails as mandatory
        empty = [row for row in self.get("taxes") or [] if not row.get("charge_kind")]
        super()._set_defaults()
        for row in empty:
            row.charge_kind = None

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        return {}
