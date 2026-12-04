# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Consignor Report document (ZAK-012): structure and numbering.

The movements are in consignor_report_movements.py (docs/закупівлі/звіт-комітенту.md «Рухи по регістрах»); checks
are added by later tasks.
"""

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ЗК"


class ConsignorReport(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        # docs «Підсумки документа»: the server recounts the totals of the rows before saving
        rows = self.get("inventory") or []
        self.document_amount = sum(float(row.get("total") or 0) for row in rows)
        self.vat_amount = sum(float(row.get("vat_amount") or 0) for row in rows)
        self.commission_amount = sum(float(row.get("row_commission_amount") or 0) for row in rows)
        self.payable_amount = round(self.document_amount - self.commission_amount, 2)

    def make_movements(self):
        from beeone_app.purchases.doctype.consignor_report.consignor_report_movements import make_movements

        return make_movements(self)
