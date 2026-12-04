# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Rent Accrual document, «Нарахування оренди» (MAI-027, MAI-028): structure, numbering, rights.

Field reactions and the A1 calculation are in rent_accrual_form.py (MAI-028); checks on write and posting are here (MAI-029).
Source: docs/майно/нарахування-оренди.md (Нумерація і дата; Поля шапки; Табличні частини; Права; Перевірки при записі і проведенні).
"""

import frappe
from frappe import _
from frappe.beeone.registers import posting
from frappe.utils import flt, getdate

from beeone_app.assets import lease_state
from beeone_app.assets.doctype.rent_accrual import rent_accrual_form as form  # noqa: F401  registers the reactions
from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Rent Accrual"
DEFAULT_PREFIX = "НО"
SUPPLIER_SETTLEMENTS = "Supplier Settlements"
INCOME_EXPENSE = "Income Expense"
MANAGEMENT_ENTRY = "Management Entry"
MOVEMENT_REGISTERS = [SUPPLIER_SETTLEMENTS, INCOME_EXPENSE, MANAGEMENT_ENTRY]


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; keeps the registers already declared)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    if not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = MOVEMENT_REGISTERS + [name for name in current if name not in MOVEMENT_REGISTERS]
    if current == wanted:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def on_doctype_update():
    ensure_movement_registers()


class RentAccrual(HiveFirmDocument):
    def autoname(self):
        # default rule: НО-2026-00001, the counter restarts every year per organization
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_submit(self):
        ensure_movement_registers()

    def make_movements(self) -> dict:
        """Debt to the lessor, expense turnover, УП-НО-1 Дт 70 Кт 31.1 on `amount_net`, УП-НО-2 Дт 34 Кт 31.1 on VAT."""
        from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

        chart = _chart()
        payer = form.is_vat_payer(self)
        result = {SUPPLIER_SETTLEMENTS: [], INCOME_EXPENSE: [], MANAGEMENT_ENTRY: []}
        for row in self.get("leases") or []:
            amount = float(flt(row.amount, 2))
            if not row.lease or amount <= 0:
                continue
            lease = frappe.db.get_value(
                "Lease Agreement",
                row.lease,
                ["counterparty", "contract", "income_expense_item", "department"],
                as_dict=True,
            )
            net = float(flt(row.amount_net, 2)) if payer else amount
            vat = float(flt(row.vat_amount, 2)) if payer else 0.0
            result[SUPPLIER_SETTLEMENTS].append(
                {
                    "organization": self.organization,
                    "counterparty": lease.counterparty,
                    "contract": lease.contract,
                    "settlement_document_type": self.doctype,
                    "settlement_document": self.name,
                    "supplier_order": None,
                    "settlement_type": "debt",
                    "amount_currency": amount,
                    "amount": amount,
                    "direction": "receipt",
                }
            )
            result[INCOME_EXPENSE].append(
                {
                    "organization": self.organization,
                    "department": lease.department,
                    "business_line": self.business_line,
                    "income_expense_item": lease.income_expense_item,
                    "expense": net,
                    "direction": "expense",
                }
            )
            credit = (lease.counterparty, lease.contract)
            if net > 0:
                result[MANAGEMENT_ENTRY].append(
                    _entry(
                        self, chart, "70", "31.1", net, "УП-НО-1 Нарахування оренди",
                        debit_values=(lease.income_expense_item, self.business_line),
                        credit_values=credit,
                    )
                )
            if vat > 0:
                result[MANAGEMENT_ENTRY].append(
                    _entry(
                        self, chart, "34", "31.1", vat, "УП-НО-2 ПДВ з оренди",
                        credit_values=credit,
                    )
                )
        return result

    def validate(self):
        super().validate()
        self.check_month_end()
        self.check_rows()
        if posting.period_locked(self):
            frappe.throw(_("Cannot edit locked period"))

    def _check_before_post(self):
        super()._check_before_post()
        if not self.get("leases"):
            frappe.throw(_("Додайте договори оренди"))

    def check_month_end(self):
        if self.posting_date and getdate(self.posting_date) != form.month_end(self.posting_date):
            frappe.throw(_("Оренда нараховується на кінець місяця"))

    def check_rows(self):
        seen = set()
        for row in self.get("leases") or []:
            number, lease = row.idx, row.lease
            if not lease:
                continue
            if not self.lease_fits(lease):
                frappe.throw(_("Рядок {0}: договір {1} не підходить до документа").format(number, lease))
            if lease in seen:
                frappe.throw(_("Рядок {0}: договір {1} вже є в документі").format(number, lease))
            seen.add(lease)
            if not self.posting_date:
                continue
            end_date = frappe.db.get_value("Lease Agreement", lease, "end_date")
            if not lease_state.rented_days(lease, self.posting_date, end_date):
                frappe.throw(_("Рядок {0}: за договором {1} у цьому місяці майна в оренді немає").format(number, lease))
            accrued = lease_state.accrued_in_month(lease, self.posting_date, exclude=self.name)
            if accrued:
                frappe.throw(
                    _("Рядок {0}: оренду за договором {1} за цей місяць уже нараховано документом {2}").format(
                        number, lease, accrued
                    )
                )
            if flt(row.amount) <= 0:
                frappe.throw(_("Рядок {0}: сума має бути більше нуля").format(number))

    def lease_fits(self, lease) -> bool:
        values = frappe.db.get_value(
            "Lease Agreement", lease, ["lease_kind", "organization", "deletion_mark"], as_dict=True
        )
        return bool(
            values
            and values.lease_kind == lease_state.OPERATING
            and values.organization == self.organization
            and not values.deletion_mark
        )
