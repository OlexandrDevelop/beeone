# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe
from frappe.model.document import Document


class LedgerAccount(Document):
    def validate(self):
        self.display_title = f"{self.code} {self.account_name}".strip()
        if len(self.get("subconto") or []) > 3:
            frappe.throw("A ledger account can have at most three subconto kinds")
