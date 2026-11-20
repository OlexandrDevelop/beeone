# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Item Barcode register according to docs/номенклатура/штрихкоди.md (NOM-018)."""

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime


DIGIT_TYPES = {13: "ean13", 8: "ean8", 12: "upca", 14: "itf14"}


def detect_type(barcode):
    """docs/номенклатура/штрихкоди.md (При зміні): by the length and the content of the code."""
    code = "".join((barcode or "").split())
    if not code.isdigit():
        return "other"
    if len(code) == 13 and code.startswith("21") and code[7:12] == "00000":
        return "weighed"
    return DIGIT_TYPES.get(len(code), "other")


class ItemBarcode(Document):
    def validate(self):
        # the scanner adds spaces and line feeds: they are dropped
        self.barcode = "".join((self.barcode or "").split())
        # the user may set only «Інший» / «Внутрішній» by hand, otherwise the type follows the code
        if self.barcode_type not in ("other", "internal"):
            self.barcode_type = detect_type(self.barcode)
        if not self.created_on:
            self.created_on = now_datetime()
