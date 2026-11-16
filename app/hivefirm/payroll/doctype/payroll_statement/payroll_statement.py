# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Payroll Statement document (ZAR-077): structure and numbering only.

The document is not submittable and writes no registers. Field behaviour, filling, the state machine
and the totals are added by ZAR-078…ZAR-086.
"""

import frappe
from frappe.utils import formatdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПВ"
# Selects that the user must choose consciously: Frappe would otherwise fill the first option
CHOSEN_SELECTS = ("payout_method", "cash_account_type")


class PayrollStatement(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def _set_defaults(self):
        chosen = {fieldname: self.get(fieldname) for fieldname in CHOSEN_SELECTS}
        super()._set_defaults()
        for fieldname, value in chosen.items():
            if not value:
                self.set(fieldname, None)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def get_title(self):
        return f"Платіжна відомість № {self.name} від {formatdate(self.posting_date, 'dd.mm.yyyy')}"

    def make_movements(self):
        return {}
