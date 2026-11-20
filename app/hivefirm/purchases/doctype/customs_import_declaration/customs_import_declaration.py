# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Customs Import Declaration document (ZAK-043, ZAK-044): structure, numbering and the checks on save.

The duty and the VAT (A1) are counted by customs_import_declaration_form.py; posting and register movements are added by
later tasks (ZAK-045, ZAK-046).
"""

from decimal import Decimal

import frappe
from frappe.utils import getdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for
from hivefirm.purchases import pricing
from hivefirm.purchases.doctype.customs_import_declaration.customs_import_declaration_form import _receipt_rows

DEFAULT_PREFIX = "МД"
_dec = pricing._dec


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
        self.check_declared_rows()

    def before_submit(self):
        if not self.get("goods"):
            frappe.throw("Заповніть табличну частину „Товари“", frappe.MandatoryError)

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
            if receipt and row.get("item"):
                self.check_quantity(row, receipt)
            code = row.get("customs_code") or ""
            if not (len(code) == 10 and code.isdigit()):
                frappe.throw(f"Рядок {number}: код УКТЗЕД має 10 цифр")
            if not row.get("customs_value") or row.customs_value <= 0:
                frappe.throw(f"Рядок {number}: митна вартість має бути більше нуля")
            if _dec(row.get("duty_rate")) < 0 or _dec(row.get("duty_rate")) > 100:
                frappe.throw(f"Рядок {number}: ставка мита має бути від 0 до 100")
            if _dec(row.get("duty_amount")) < 0:
                frappe.throw(f"Рядок {number}: мито не може бути від'ємним")
            if _dec(row.get("vat_amount")) < 0:
                frappe.throw(f"Рядок {number}: ПДВ не може бути від'ємним")

    def check_quantity(self, row, receipt):
        """The warehouse and the quantity come from the receipt rows; the quantity is not more than the receipt row has."""
        if frappe.db.get_value("Purchase Receipt", receipt, "docstatus") != 1:
            frappe.throw(f"Рядок {row.idx}: накладна {receipt} не проведена")
        if self.get("supplier") and frappe.db.get_value("Purchase Receipt", receipt, "counterparty") != self.supplier:
            frappe.throw(f"Рядок {row.idx}: накладна {receipt} не належить постачальнику {self.supplier}")
        available = sum(
            (_dec(r.qty) * (_dec(r.conversion_factor) or Decimal(1)) for r in _receipt_rows(receipt) if r.item == row.item),
            Decimal(0),
        )
        if _dec(row.get("quantity")) > available:
            frappe.throw(f"Рядок {row.idx}: кількість більша за кількість у накладній {receipt}")

    def check_declared_rows(self):
        """A receipt row is declared once: another declaration that is not canceled must not have the same receipt and item."""
        for row in self.get("goods") or []:
            if not (row.get("purchase_receipt") and row.get("item")):
                continue
            other = frappe.db.sql(
                "select d.`name` from `tabCustoms Import Declaration Item` g "
                "join `tabCustoms Import Declaration` d on d.`name` = g.`parent` "
                "where d.`docstatus` < 2 and d.`name` != %s and g.`purchase_receipt` = %s and g.`item` = %s limit 1",
                (self.name or "", row.purchase_receipt, row.item),
            )
            if other:
                frappe.throw(f"Рядок {row.idx}: товар уже оформлено декларацією {other[0][0]}")
