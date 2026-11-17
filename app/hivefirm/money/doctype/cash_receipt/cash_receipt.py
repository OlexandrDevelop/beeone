# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Cash Receipt document, «Надходження в касу» (GRO-010): structure, numbering, rights.

Field behaviour, checks, movements and the cashier's own-box restriction are added by GRO-102…GRO-113.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПКО"


class CashReceipt(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        self.check_rate()

    def check_rate(self):
        """А1: a foreign currency needs a rate on or before the document date."""
        from hivefirm.money.doctype.cash_receipt.cash_receipt_form import get_rate

        from hivefirm.company.settings import get_setting

        if not get_setting("accounting_currency"):
            return
        if self.currency and not get_rate(self.currency, self.posting_date or frappe.utils.today()):
            date = str(self.posting_date or frappe.utils.today())[:10]
            frappe.throw(f"Не задано курс валюти {self.currency} на {date}")

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        return {}
