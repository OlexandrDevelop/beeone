# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Customs Import Declaration document (ZAK-043, ZAK-044): structure, numbering and the checks on save.

The duty and the VAT (A1) are counted by customs_import_declaration_form.py; posting and register movements are added by
later tasks (ZAK-045, ZAK-046).
"""

import frappe
from frappe.utils import getdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "МД"


class CustomsImportDeclaration(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_declaration_number()
        self.check_contract()
        self.check_rows()

    def check_declaration_number(self):
        number = self.get("declaration_number")
        if not number:
            return
        found = frappe.db.get_value(
            self.doctype,
            {"organization": self.organization, "declaration_number": number, "name": ["!=", self.name or ""]},
            "name",
        )
        if found:
            frappe.throw(f"Митна декларація {number} уже внесена: {found}")

    def check_contract(self):
        contract = self.get("customs_contract")
        if contract and frappe.db.get_value("Counterparty Contract", contract, "counterparty") != self.get("customs"):
            frappe.throw(f"Договір {contract} не належить митниці {self.get('customs')}")

    def check_rows(self):
        posting = getdate(self.posting_date) if self.get("posting_date") else None
        for row in self.get("goods") or []:
            number = row.idx
            receipt = row.get("purchase_receipt")
            if receipt:
                date = frappe.db.get_value("Purchase Receipt", receipt, "posting_date")
                if posting and date and posting < getdate(date):
                    frappe.throw(f"Дата декларації раніше дати накладної {receipt}")
                if row.get("item") and not frappe.db.exists("Purchase Receipt Item", {"parent": receipt, "item": row.item}):
                    frappe.throw(f"Рядок {number}: товар {row.item} не входить у накладну {receipt}")
            code = row.get("customs_code") or ""
            if not (len(code) == 10 and code.isdigit()):
                frappe.throw(f"Рядок {number}: код УКТЗЕД має 10 цифр")
            if not row.get("customs_value") or row.customs_value <= 0:
                frappe.throw(f"Рядок {number}: митна вартість має бути більше нуля")
