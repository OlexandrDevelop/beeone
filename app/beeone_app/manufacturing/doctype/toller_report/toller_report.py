# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Toller Report document (VYR-017, VYR-018, VYR-019): structure, numbering, checks, movements.

Field behaviour is in toller_report_form.py. Source of truth for the movements: docs/виробництво/звіт-давальцю.md
(«Рухи по регістрах», «Скасування проведення і повторне проведення»). The registers written: «Запаси на складах»
(expense of the customer's raw material, physically), «Розрахунки з покупцями» (receipt «Борг»), «Доходи і витрати»,
«Продажі», «ПДВ: перша подія» (as for the Service Act) and «Управлінський» (УП-ЗД-1, УП-ЗД-2). The accounting
entries ДЗ-1…ДЗ-3 are BUH-263. Cancelling and editing a posted document are done by the platform from the lists
returned by `make_movements`.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ЗД"
# the functional options the visibility of the fields depends on (read by the form through `__onload`)
FUNCTIONAL_OPTIONS = ("use_multiple_organizations",)

DOCTYPE = "Toller Report"
IN_WAREHOUSES = "Stock In Warehouses"
SETTLEMENTS = "Customer Settlements"
INCOME = "Income Expense"
SALES = "Sales Register"
FIRST_EVENT = "VAT First Event"
MANAGEMENT = "Management Entry"
MOVEMENT_REGISTERS = [IN_WAREHOUSES, SETTLEMENTS, INCOME, SALES, FIRST_EVENT, MANAGEMENT]
BY_DOCUMENTS = "by_documents"
REVENUE_ITEM = "sales_revenue"
EVENT_KIND = "service_document"  # «Оформлення документа про послуги» (docs/пдв/перерахування.md)
MONEY = Decimal("0.01")


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; keeps registers declared by other parts)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = list(meta.movement_registers(DOCTYPE))
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def on_doctype_update():
    ensure_movement_registers()


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value) -> float:
    return float(Decimal(value).quantize(MONEY, rounding=ROUND_HALF_UP))


class TollerReport(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_contract()
        self.check_processing_fee()
        self.check_quantities()
        self.check_received_materials()

    def before_submit(self):
        ensure_movement_registers()
        if not self.get("products") or not self.get("materials_used"):
            frappe.throw(_("Заповніть таблиці „Готова продукція“ і „Витрачена сировина“"))

    def before_cancel(self):
        self.check_no_tax_invoice()

    def check_no_tax_invoice(self):
        """«Скасувати не можна, якщо за документом складено податкову накладну»: the invoice is cancelled first."""
        if self.get("name") and frappe.db.exists(
            FIRST_EVENT,
            {
                "direction": "issued",
                "movement": "expense",
                "registrar_type": "Tax Invoice",
                "event_document_type": DOCTYPE,
                "event_document": self.name,
            },
        ):
            frappe.throw(_("За документом складено податкову накладну"))

    def check_contract(self):
        """«Договір {д} не належить замовнику {к}»."""
        if not self.contract:
            return
        owner = frappe.db.get_value("Counterparty Contract", self.contract, "counterparty")
        if owner != self.counterparty:
            frappe.throw(
                _("Договір {0} не належить замовнику {1}").format(
                    frappe.bold(self.contract), frappe.bold(_title("Counterparty", "counterparty_name", self.counterparty))
                )
            )

    def check_processing_fee(self):
        if flt(self.processing_fee) < 0:
            frappe.throw(_("Вартість переробки не може бути від'ємною"))

    def check_quantities(self):
        for table in ("products", "materials_used"):
            for row in self.get(table) or []:
                if flt(row.quantity) <= 0:
                    frappe.throw(_("Рядок {0}: кількість має бути більшою за нуль").format(row.idx))

    def check_received_materials(self):
        """The quantity written off does not exceed the raw material received from the customer (balance of 022)."""
        from beeone_app.manufacturing.doctype.toller_report.toller_report_form import received_balances

        written_off = {}
        for row in self.get("materials_used") or []:
            written_off[row.item] = written_off.get(row.item, 0) + flt(row.quantity, 3)
        if not written_off:
            return
        balances = received_balances(self)
        for item, quantity in written_off.items():
            received = flt(balances.get(item, {}).get("quantity"), 3)
            if quantity > received:
                frappe.throw(
                    _("Сировини {0} замовника {1} прийнято {2}, списується {3}").format(
                        _title("Item", "item_name", item),
                        _title("Counterparty", "counterparty_name", self.counterparty),
                        _number(received),
                        _number(quantity),
                    )
                )

    # ------------------------------------------------------------ movements (VYR-019)

    def _total(self) -> Decimal:
        return _dec(self.processing_fee) + _dec(self.vat_amount)

    def stock_movements(self) -> list[dict]:
        """Expense of the customer's raw material, physically; the products do not come to the warehouse."""
        rows = []
        for no, row in enumerate(self.get("materials_used") or [], start=1):
            if not row.get("item") or not flt(row.quantity):
                continue
            rows.append(
                {
                    "organization": self.organization,
                    "warehouse": self.warehouse,
                    "bin": None,
                    "item": row.item,
                    "item_variant": None,
                    "batch": None,
                    "qty": -flt(row.quantity, 3),
                    "direction": "expense",
                    "line_no": no,
                }
            )
        return rows

    def settlement_movements(self) -> list[dict]:
        """Receipt «Борг»: the customer, the contract, this document; `processing_fee + vat_amount`."""
        amount = _money(self._total())
        if not amount:
            return []
        mode = frappe.db.get_value("Counterparty Contract", self.contract, "settlement_mode") if self.contract else None
        by_documents = mode == BY_DOCUMENTS
        return [
            {
                "organization": self.organization,
                "counterparty": self.counterparty,
                "contract": self.contract,
                "settlement_document_type": DOCTYPE if by_documents else None,
                "settlement_document": self.name if by_documents else None,
                "customer_order": None,
                "settlement_type": "debt",
                "amount_currency": amount,
                "amount": amount,
                "direction": "receipt",
            }
        ]

    def income_movements(self) -> list[dict]:
        """Income «Виручка від реалізації» for `processing_fee`."""
        amount = _money(self.processing_fee)
        if not amount:
            return []
        item = frappe.db.get_value("Income Expense Item", {"predefined_id": REVENUE_ITEM})
        return [
            {
                "organization": self.organization,
                "department": None,
                "business_line": self.business_line,
                "income_expense_item": item,
                "order_type": None,
                "order": None,
                "income": amount,
                "direction": "receipt",
            }
        ]

    def sales_movements(self) -> list[dict]:
        """The sale of the service `service_item`; the cost comes from the closing of the month."""
        amount, vat = _money(self.processing_fee), _money(self.vat_amount)
        if not self.service_item or not (amount or vat):
            return []
        return [
            {
                "organization": self.organization,
                "sales_document_type": DOCTYPE,
                "sales_document": self.name,
                "counterparty": self.counterparty,
                "contract": self.contract,
                "customer_order": None,
                "item": self.service_item,
                "item_variant": None,
                "batch": None,
                "warehouse": None,
                "department": None,
                "responsible": None,
                "business_line": self.business_line,
                "discount_card": None,
                "currency": None,
                "qty": 0,
                "amount": amount,
                "vat_amount": vat,
                "amount_currency": _money(self._total()),
                "discount_amount": 0,
                "cost": 0,
                "direction": "receipt",
            }
        ]

    def first_event_movements(self) -> list[dict]:
        """As for the Service Act: «issued» on the amount with VAT, when the organization is a VAT payer and the
        customer has a tax number; a zero VAT writes nothing."""
        from beeone_app.company.policy import is_vat_payer
        from beeone_app.company.settings import is_enabled

        vat = _money(self.vat_amount)
        if not vat or not is_enabled("use_vat_accounting"):
            return []
        if not is_vat_payer(self.organization, self.posting_date):
            return []
        if not frappe.db.get_value("Counterparty", self.counterparty, "itn"):
            return []
        return [
            {
                "organization": self.organization,
                "direction": "issued",
                "counterparty": self.counterparty,
                "contract": self.contract,
                "event_document_type": DOCTYPE,
                "event_document": self.name,
                "vat_rate": self.vat_rate,
                "event_kind": EVENT_KIND,
                "base": _money(self.processing_fee),
                "vat_amount": vat,
                "event_date": self.posting_date,
                "movement": "receipt",
            }
        ]

    def management_entries(self) -> list[dict]:
        """УП-ЗД-1: Дт 30.1 Кт 60 on `processing_fee`; УП-ЗД-2: Дт 30.1 Кт 34 on `vat_amount`."""
        from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

        fee, vat = _money(self.processing_fee), _money(self.vat_amount)
        if not (fee or vat):
            return []
        chart = _chart()
        debtor = (self.counterparty, self.contract, (DOCTYPE, self.name))
        entries = []
        if fee:
            item = frappe.db.get_value("Income Expense Item", {"predefined_id": REVENUE_ITEM})
            entries.append(
                _entry(
                    self, chart, "30.1", "60", fee, "УП-ЗД-1 Послуги переробки",
                    debit_values=debtor, credit_values=(item, self.business_line),
                )
            )
        if vat:
            entries.append(
                _entry(
                    self, chart, "30.1", "34", vat, "УП-ЗД-2 ПДВ з послуг переробки",
                    debit_values=debtor, credit_values=("vat",),
                )
            )
        return entries

    def make_movements(self):
        return {
            IN_WAREHOUSES: self.stock_movements(),
            SETTLEMENTS: self.settlement_movements(),
            INCOME: self.income_movements(),
            SALES: self.sales_movements(),
            FIRST_EVENT: self.first_event_movements(),
            MANAGEMENT: self.management_entries(),
        }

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


def _number(value):
    return f"{value:.3f}".rstrip("0").rstrip(".")
