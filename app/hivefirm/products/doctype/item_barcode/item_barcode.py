# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item Barcode register according to docs/номенклатура/штрихкоди.md (NOM-018)."""

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime


class ItemBarcode(Document):
    def validate(self):
        self.barcode = (self.barcode or "").strip()
        if not self.created_on:
            self.created_on = now_datetime()
