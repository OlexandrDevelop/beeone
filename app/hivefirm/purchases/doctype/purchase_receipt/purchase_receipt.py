# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Purchase Receipt document (ZAK-027): structure, numbering, totals and register movements.

The movements are in purchase_receipt_movements.py (docs/закупівлі/прибуткова-накладна.md «Рухи по регістрах»).
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПН"


class PurchaseReceipt(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        # docs: document_amount = Σ total, vat_amount = Σ vat_amount of the rows; the server recounts before saving
        rows = self.get("inventory") or []
        self.document_amount = sum(float(row.get("total") or 0) for row in rows)
        self.vat_amount = sum(float(row.get("vat_amount") or 0) for row in rows)

    def make_movements(self):
        from hivefirm.purchases.doctype.purchase_receipt.purchase_receipt_movements import make_movements

        return make_movements(self)
