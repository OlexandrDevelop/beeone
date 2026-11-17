# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Payment Request document, «Заявка на витрачання коштів» (GRO-017): structure, numbering, rights.

Field behaviour, checks, states, movements and «paid» are added by GRO-230…GRO-240.
"""

import frappe
from frappe.beeone import numbering as platform_numbering

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ЗВ"
DEFAULT_DIGITS = 5


class PaymentRequest(HiveFirmDocument):
    def autoname(self):
        if platform_numbering.get_setting_for(self):
            self.name = name_for(self, DEFAULT_PREFIX)
            return
        # default rule: ЗВ-2026-00001, the counter restarts every year
        year = frappe.utils.getdate(self.posting_date).strftime("%Y")
        self.name = platform_numbering.next_name(
            f"{DEFAULT_PREFIX}-{year}",
            DEFAULT_DIGITS,
            reset=platform_numbering.RESET_NEVER,
            separator="-",
            ref_doctype=self.doctype,
        )

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        return {}
