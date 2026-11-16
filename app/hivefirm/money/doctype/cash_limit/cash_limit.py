# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe
from frappe.model.document import Document


class CashLimit(Document):
    """Periodic information register «Ліміти готівкових розрахунків» (GRO-010): structure only.

    The key is the pair (period_start, counterparty_type): it is the name. The duplicate is rejected before the
    INSERT, so the PostgreSQL transaction is not aborted.
    """

    def autoname(self):
        # the name is built from the key, so the mandatory key fields are checked before it
        self._validate_mandatory()
        self.name = f"{self.counterparty_type}-{self.period_start}"
        if frappe.db.exists("Cash Limit", self.name):
            raise frappe.DuplicateEntryError("Cash Limit", self.name, None)
