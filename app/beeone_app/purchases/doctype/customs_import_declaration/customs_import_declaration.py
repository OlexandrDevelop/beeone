# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Customs Import Declaration document (ZAK-043, ZAK-044): structure, numbering and the checks on save.

The duty and the VAT (A1) are counted by customs_import_declaration_form.py. Register movements (ZAK-046): the duty
raises the stock cost (A2), the duty and the VAT are the debt to the customs, the management entries УП-МДІ-1, УП-МДІ-2.
The accounting entries МДІ-1, МДІ-2 are BUH-261.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import getdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.purchases import pricing
from beeone_app.purchases.doctype.customs_import_declaration.customs_import_declaration_form import _receipt_rows

DEFAULT_PREFIX = "МД"
STOCK = "Stock"
SUPPLIER_SETTLEMENTS = "Supplier Settlements"
MANAGEMENT_ENTRY = "Management Entry"
REGISTERS = [STOCK, SUPPLIER_SETTLEMENTS, MANAGEMENT_ENTRY]
INVENTORY_ACCOUNT, VAT_ACCOUNT, SUPPLIER_ACCOUNT = "20.1", "34", "31.1"
_dec = pricing._dec


class CustomsImportDeclaration(BeeOneDocument):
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
        ensure_movement_registers()
        if not self.get("goods"):
            frappe.throw("Заповніть табличну частину „Товари“", frappe.MandatoryError)

    def before_cancel(self):
        """The declaration is the base of the credit: it cannot be canceled while an import tax invoice is posted on it."""
        invoice = frappe.db.get_value(
            "Incoming Tax Invoice",
            {"operation_kind": "import", "purchase_document_type": self.doctype, "purchase_document": self.name, "docstatus": 1},
            "name",
        )
        if invoice:
            frappe.throw(f"Скасувати не можна: на підставі проведено вхідну податкову накладну {invoice}")

    def make_movements(self):
        return {
            STOCK: self.stock_rows(),
            SUPPLIER_SETTLEMENTS: self.settlement_rows(),
            MANAGEMENT_ENTRY: self.management_rows(),
        }

    def stock_rows(self):
        """A2: the duty of the row (with the excise and the customs fees, T-2821) is a receipt of the cost without quantity on the item and the warehouse of the row; the
        sold part is moved to the cost of sales by the cost recalculation (ДВ-1), as for the landed costs."""
        rows = []
        for no, row in enumerate(self.get("goods") or [], start=1):
            amount = cost_of(row)
            if not amount or not row.get("item"):
                continue
            rows.append({"organization": self.organization, "warehouse": row.get("warehouse"), "item": row.item,
                "item_variant": None, "batch": self.row_batch(row), "customer_order": None, "qty": 0,
                "amount": float(amount), "direction": "receipt", "line_no": no})
        return rows

    def row_batch(self, row):
        receipt = row.get("purchase_receipt")
        if not (receipt and row.get("item")):
            return None
        return frappe.db.get_value("Purchase Receipt Item", {"parent": receipt, "item": row.item}, "batch") or None

    def totals(self):
        """(the cost part — duty, excise, customs fees; the VAT) of the declaration: the debt to the customs."""
        goods = self.get("goods") or []
        return (sum((cost_of(r) for r in goods), Decimal(0)),
            sum((_dec(r.get("vat_amount")) for r in goods), Decimal(0)))

    def settlement_rows(self):
        """The debt to the customs: duty_total + excise_total + fee_total + vat_total, the settlement document is this declaration."""
        duty, vat = self.totals()
        amount = duty + vat
        if amount <= 0:
            return []
        from beeone_app.purchases.purchase_documents_movements import _currency_factor

        currency = frappe.db.get_value("Counterparty Contract", self.customs_contract, "settlement_currency")
        factor = _currency_factor(currency, self.posting_date)
        return [{"organization": self.organization, "counterparty": self.customs, "contract": self.customs_contract,
            "settlement_document_type": self.doctype, "settlement_document": self.name, "supplier_order": None,
            "settlement_type": "debt",
            "amount_currency": float((amount / factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "amount": float(amount), "direction": "receipt"}]

    def management_rows(self):
        """УП-МДІ-1: Дт 20.1 Кт 31.1 (customs) on the duty, one entry per row (20.1 keeps the item); УП-МДІ-2: Дт 34 Кт 31.1
        on the VAT (34 is kept by the tax kind «ПДВ»)."""
        from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

        chart = _chart()
        credit = (self.customs, self.customs_contract)
        rows = []
        for row in self.get("goods") or []:
            amount = float(cost_of(row))
            if amount and row.get("item"):
                rows.append(_entry(self, chart, INVENTORY_ACCOUNT, SUPPLIER_ACCOUNT, amount, "Мито за митною декларацією",
                    debit_values=(row.get("warehouse"), row.item, self.row_batch(row)), credit_values=credit))
        vat = float(self.totals()[1])
        if vat:
            kind = frappe.db.get_value("Tax Kind", {"code": "vat"})
            rows.append(_entry(self, chart, VAT_ACCOUNT, SUPPLIER_ACCOUNT, vat, "ПДВ за митною декларацією",
                debit_values=(kind,), credit_values=credit))
        return rows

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
            if _dec(row.get("excise_amount")) < 0 or _dec(row.get("fee_amount")) < 0:
                frappe.throw(f"Рядок {number}: акциз і митні збори не можуть бути від'ємними")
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


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; keeps the other registers, only the existing ones)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Customs Import Declaration")
    wanted = list(current) + [r for r in REGISTERS if r not in current and frappe.db.exists("Register", r)]
    if wanted != list(current):
        from beeone_app.hooks import ensure_document_movements

        ensure_document_movements("Customs Import Declaration", wanted)


def on_doctype_update():
    ensure_movement_registers()


def cost_of(row) -> Decimal:
    """The part of the row in the cost of the goods: the duty, the excise and the customs fees (T-2821)."""
    return _dec(row.get("duty_amount")) + _dec(row.get("excise_amount")) + _dec(row.get("fee_amount"))
