# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Processor Report document (VYR-013, VYR-014): structure, numbering and checks.

Field behaviour is in processor_report_form.py. The balance of the raw material is controlled by the register
«Запаси» at posting. Posting (VYR-015): the cost of the products (A1), the movements of «Запаси», «Розрахунки з
постачальниками» and the management entries УП-ЗП-1…3; the accounting entries ПЕР-1…ПЕР-4 are BUH-262. The register
«Запаси на складах» gets the receipt of the products on `warehouse` (empty bin, not an order warehouse; T-3122); the raw material of the
processor warehouse is not in it: the transfer to the processor writes no receipt there. Cancelling is the standard one.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ЗП"
# the functional options the visibility of the fields depends on (read by the form through `__onload`)
FUNCTIONAL_OPTIONS = ("use_multiple_organizations",)
STOCK = "Stock"
SUPPLIER_SETTLEMENTS = "Supplier Settlements"
MANAGEMENT_ENTRY = "Management Entry"
IN_WAREHOUSES = "Stock In Warehouses"
REGISTERS = [STOCK, IN_WAREHOUSES, SUPPLIER_SETTLEMENTS, MANAGEMENT_ENTRY]
INVENTORY_ACCOUNT, VAT_ACCOUNT, SUPPLIER_ACCOUNT = "20.1", "34", "31.1"
MONEY = Decimal("0.01")


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _round(value: Decimal) -> Decimal:
    return value.quantize(MONEY, rounding=ROUND_HALF_UP)


class ProcessorReport(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_contract()
        self.check_warehouses()
        self.check_processing_fee()
        self.check_quantities()
        self.check_distribution_base()

    def before_submit(self):
        ensure_movement_registers()
        if not self.get("products") or not self.get("materials_used"):
            frappe.throw(_("Заповніть таблиці „Продукція“ і „Витрачена сировина“"))
        self.calculate_costs()

    # ------------------------------------------------------------ cost (A1) and movements

    def vat_payer(self) -> bool:
        policy = frappe.db.get_value(
            "Accounting Policy",
            {"organization": self.organization, "valid_from": ["<=", self.posting_date or frappe.utils.today()]},
            "vat_payer",
            order_by="valid_from desc",
        )
        return bool(policy)

    def _unit_cost(self, row) -> Decimal:
        """Cost of a unit of the raw material at `processor_warehouse` before the document (А6; К1 makes it final)."""
        values = {"organization": self.organization, "warehouse": self.processor_warehouse, "item": row.item,
            "own": self.name or "", "own_type": self.doctype}
        found = frappe.db.sql(
            "select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabStock` "
            "where `organization` = %(organization)s and `warehouse` = %(warehouse)s and `item` = %(item)s "
            "and not (`registrar_type` = %(own_type)s and `registrar` = %(own)s)",
            values,
        )
        qty, amount = (_dec(found[0][0]), _dec(found[0][1])) if found else (Decimal(0), Decimal(0))
        return amount / qty if qty > 0 else Decimal(0)

    def calculate_costs(self):
        """A1: `cost` of the raw material rows, C = Σ cost + processing_fee (+ vat_amount for a non-payer of VAT),
        `cost` of the products by `distribution_base`, the last row takes the rounding rest."""
        raw = Decimal(0)
        for row in self.get("materials_used") or []:
            row.cost = float(_round(_dec(row.quantity) * self._unit_cost(row)))
            raw += _dec(row.cost)
        total = raw + _dec(self.processing_fee)
        if not self.vat_payer():
            total += _dec(self.vat_amount)
        products = self.get("products") or []
        base = sum((_dec(r.distribution_base) for r in products), Decimal(0))
        left = total
        for index, row in enumerate(products):
            part = left if index == len(products) - 1 else _round(total * _dec(row.distribution_base) / base)
            row.cost = float(part)
            left -= part
        return raw

    def make_movements(self):
        raw = self.calculate_costs()
        return {
            STOCK: self.stock_rows(),
            IN_WAREHOUSES: self.in_warehouses_rows(),
            SUPPLIER_SETTLEMENTS: self.settlement_rows(),
            MANAGEMENT_ENTRY: self.management_rows(raw),
        }

    def stock_rows(self):
        rows = []
        for table, warehouse, sign, direction in (
            ("materials_used", self.processor_warehouse, -1, "expense"),
            ("products", self.warehouse, 1, "receipt"),
        ):
            for no, row in enumerate(self.get(table) or [], start=1):
                if not row.get("item") or not _dec(row.quantity):
                    continue
                rows.append({"organization": self.organization, "warehouse": warehouse, "item": row.item,
                    "item_variant": None, "batch": None, "customer_order": None, "production_order": None,
                    "qty": float(sign * _dec(row.quantity)), "amount": float(sign * _dec(row.cost)),
                    "direction": direction, "line_no": no})
        return rows

    def in_warehouses_rows(self):
        """Receipt of the products on the physical stock of `warehouse`, as «Запаси» (no bins in the document)."""
        if not self.warehouse or frappe.db.get_value("Business Unit", self.warehouse, "use_order_scheme"):
            return []
        return [{"organization": self.organization, "warehouse": self.warehouse, "bin": None, "item": row.item,
            "item_variant": None, "batch": None, "qty": float(_dec(row.quantity)), "direction": "receipt", "line_no": no}
            for no, row in enumerate(self.get("products") or [], start=1) if row.get("item") and _dec(row.quantity)]

    def settlement_rows(self):
        """The debt to the processor: processing_fee + vat_amount, the settlement document is this document."""
        amount = _dec(self.processing_fee) + _dec(self.vat_amount)
        if amount <= 0:
            return []
        from beeone_app.purchases.purchase_documents_movements import _currency_factor

        currency = frappe.db.get_value("Counterparty Contract", self.contract, "settlement_currency")
        factor = _currency_factor(currency, self.posting_date)
        return [{"organization": self.organization, "counterparty": self.counterparty, "contract": self.contract,
            "settlement_document_type": self.doctype, "settlement_document": self.name, "supplier_order": None,
            "settlement_type": "debt", "amount_currency": float(_round(amount / factor)),
            "amount": float(amount), "direction": "receipt"}]

    def management_rows(self, raw: Decimal):
        """УП-ЗП-1: Дт 20.1 (products) Кт 20.1 (raw, processor warehouse) on Σ of the raw cost; УП-ЗП-2: Дт 20.1 Кт 31.1
        on processing_fee; УП-ЗП-3: Дт 34 Кт 31.1 on vat_amount. The 20.1 debit is split by the product rows."""
        from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

        chart = _chart()
        credit = (self.counterparty, self.contract)
        rows = []
        products = [r for r in self.get("products") or [] if r.get("item")]
        base = sum((_dec(r.distribution_base) for r in products), Decimal(0))

        def split(total: Decimal):
            """[(product row, share)] of `total` by distribution_base, the last row takes the rest."""
            left = total
            for index, row in enumerate(products):
                part = left if index == len(products) - 1 else _round(total * _dec(row.distribution_base) / base)
                left -= part
                yield row, part

        materials = [r for r in self.get("materials_used") or [] if r.get("item") and _dec(r.cost)]
        # УП-ЗП-1: one entry per raw row, debit to the products by distribution_base
        for raw_row in materials:
            for product, part in split(_dec(raw_row.cost)):
                if part:
                    rows.append(_entry(self, chart, INVENTORY_ACCOUNT, INVENTORY_ACCOUNT, float(part),
                        "Сировина переробника у собівартість продукції",
                        debit_values=(self.warehouse, product.item, None),
                        credit_values=(self.processor_warehouse, raw_row.item, None)))
        fee = _dec(self.processing_fee)
        for product, part in split(fee):
            if part:
                rows.append(_entry(self, chart, INVENTORY_ACCOUNT, SUPPLIER_ACCOUNT, float(part),
                    "Послуги переробки у собівартість продукції",
                    debit_values=(self.warehouse, product.item, None), credit_values=credit))
        vat = _dec(self.vat_amount)
        if vat:
            kind = frappe.db.get_value("Tax Kind", {"code": "vat"})
            rows.append(_entry(self, chart, VAT_ACCOUNT, SUPPLIER_ACCOUNT, float(vat), "ПДВ послуг переробки",
                debit_values=(kind,), credit_values=credit))
        return rows

    def check_contract(self):
        """«Договір {д} не належить переробнику {к}»."""
        if not self.contract:
            return
        owner = frappe.db.get_value("Counterparty Contract", self.contract, "counterparty")
        if owner != self.counterparty:
            frappe.throw(
                _("Договір {0} не належить переробнику {1}").format(
                    frappe.bold(self.contract), frappe.bold(_title("Counterparty", "counterparty_name", self.counterparty))
                )
            )

    def check_warehouses(self):
        """«Склад {с} належить іншій організації»."""
        from beeone_app.manufacturing.doctype.processor_report.processor_report_form import unit_organization

        for field in ("warehouse", "processor_warehouse"):
            unit = self.get(field)
            owner = unit_organization(unit)
            if owner and owner != self.organization:
                frappe.throw(_("Склад {0} належить іншій організації").format(frappe.bold(unit)))

    def check_processing_fee(self):
        if flt(self.processing_fee) < 0:
            frappe.throw(_("Вартість переробки не може бути від'ємною"))

    def check_quantities(self):
        for table in ("products", "materials_used"):
            for row in self.get(table) or []:
                if flt(row.quantity) <= 0:
                    frappe.throw(_("Рядок {0}: кількість має бути більшою за нуль").format(row.idx))

    def check_distribution_base(self):
        """Σ of `distribution_base` of the products is above zero."""
        rows = self.get("products") or []
        if rows and sum(flt(row.distribution_base) for row in rows) <= 0:
            frappe.throw(_("Вкажіть базу розподілу собівартості"))

    def onload(self):
        """The VAT payer flag of the organization policy on the posting date: `vat_amount` is visible for it."""
        vat_payer = None
        if self.organization:
            vat_payer = frappe.db.get_value(
                "Accounting Policy",
                {"organization": self.organization, "valid_from": ["<=", self.posting_date or frappe.utils.today()]},
                "vat_payer",
                order_by="valid_from desc",
            )
        self.set_onload("vat_payer", bool(vat_payer))
        for option in FUNCTIONAL_OPTIONS:
            self.set_onload(option, bool(frappe.db.get_single_value("BeeOne Settings", option)))


def _title(doctype, field, name):
    return (frappe.db.get_value(doctype, name, field) if name else None) or name


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; keeps the other registers, only the existing ones)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Processor Report")
    wanted = list(current) + [r for r in REGISTERS if r not in current and frappe.db.exists("Register", r)]
    if wanted != list(current):
        from beeone_app.hooks import ensure_document_movements

        ensure_document_movements("Processor Report", wanted)


def on_doctype_update():
    ensure_movement_registers()
