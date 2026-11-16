# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Ledger Period Closing document, «Закриття періоду (бухоблік)» (BUH-009): structure, numbering, rights.

The steps, filling and posting are added by BUH-110…118.
"""

import frappe
from frappe.utils import get_last_day

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for
from hivefirm.ledger.closing import worst_state

DEFAULT_PREFIX = "ЗПБ"
END_OF_DAY = "23:59:59"


class LedgerPeriodClosing(HiveFirmDocument):
    def _set_posting_moment(self):
        # the date is always the last day of the month, the time is the end of the day; the caller's values are ignored
        if self.period:
            self.posting_date = get_last_day(self.period)
            self.posting_time = END_OF_DAY

    def autoname(self):
        if not self.period:
            frappe.throw(frappe._("Місяць"), frappe.MandatoryError)
        self._set_posting_moment()
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        self.owner = frappe.session.user

    def validate(self):
        self._set_posting_moment()
        self.closing_state = worst_state(row.state for row in self.get("steps") or []) if self.get("steps") else None
