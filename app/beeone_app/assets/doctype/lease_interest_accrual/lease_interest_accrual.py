# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Lease Interest Accrual document, «Нарахування за фінансовою орендою» (MAI-032): structure, numbering, rights.

Checks on save (MAI-033); MAI-034 adds the movements («Доходи і витрати», «Управлінський» УП-ФЛ-1) and the check on
cancelling. The accounting entry ФЛ-3 is BUH-223.
Source: docs/майно/нарахування-за-фінансовою-орендою.md (Нумерація і дата; Поля шапки; Поведінка полів; Перевірки;
Рухи по регістрах; Скасування проведення).
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.assets.doctype.lease_interest_accrual import lease_interest_accrual_form as form
from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DOCTYPE = "Lease Interest Accrual"
DEFAULT_PREFIX = "НЛ"
INCOME_EXPENSE = "Income Expense"
MANAGEMENT_ENTRY = "Management Entry"
MOVEMENT_REGISTERS = [INCOME_EXPENSE, MANAGEMENT_ENTRY]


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


class LeaseInterestAccrual(HiveFirmDocument):
    def autoname(self):
        # default rule: НЛ-2026-00001, the counter restarts every year per organization
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_submit(self):
        ensure_movement_registers()

    def before_cancel(self):
        if self.later_accrual():
            frappe.throw(
                _("Є проведені нарахування за пізніші періоди: спочатку скасуйте їх"), frappe.ValidationError
            )

    def later_accrual(self):
        """A posted accrual of the same lease for a later date of the schedule, or None."""
        return frappe.db.get_value(
            "Lease Interest Accrual",
            {"lease": self.lease, "docstatus": 1, "schedule_date": [">", self.schedule_date], "name": ["!=", self.name]},
            "name",
        )

    def make_movements(self) -> dict:
        """Expense turnover and УП-ФЛ-1 Дт 70 (item; business line) Кт 36 (lessor; contract) on `amount`."""
        from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _entry

        amount = float(flt(self.amount, 2))
        if amount <= 0:
            return {INCOME_EXPENSE: [], MANAGEMENT_ENTRY: []}
        chart = frappe.get_doc("Chart of Accounts", {"account_doctype": "Management Account"})
        lessor = frappe.db.get_value("Lease Agreement", self.lease, ["counterparty", "contract"], as_dict=True)
        return {
            INCOME_EXPENSE: [
                {
                    "organization": self.organization,
                    "business_line": self.business_line,
                    "income_expense_item": self.income_expense_item,
                    "expense": amount,
                    "direction": "expense",
                }
            ],
            MANAGEMENT_ENTRY: [
                _entry(
                    self, chart, "70", "36", amount, "УП-ФЛ-1 Відсотки за фінансовою орендою",
                    debit_values=(self.income_expense_item, self.business_line),
                    credit_values=(lessor.counterparty, lessor.contract),
                )
            ],
        }

    def validate(self):
        self.check_date_and_lease()

    def check_date_and_lease(self):
        if not self.lease:
            return
        values = frappe.db.get_value(
            "Lease Agreement", self.lease, ["lease_kind", "organization"], as_dict=True
        )
        if not values or values.lease_kind != form.FINANCE:
            frappe.throw(_("Договір {0}: потрібен вид оренди „Фінансова оренда“").format(self.lease))
        if self.lease not in form.received_leases(self.organization):
            frappe.throw(_("Майно за договором {0} ще не отримано у фінансову оренду").format(self.lease))
        self.check_schedule_date()

    def check_schedule_date(self):
        if not self.schedule_date:
            return
        day = getdate(self.schedule_date)
        rows = form.schedule_rows(self.lease)
        row = next((r for r in rows if getdate(r.payment_date) == day), None)
        if row is None:
            frappe.throw(
                _("Дати {0} немає в графіку платежів договору {1}").format(form.fmt(day), self.lease)
            )
        done = form.accrued_dates(self.lease, self.name)
        if day in done:
            frappe.throw(_("Відсотки за {0} уже нараховано").format(form.fmt(day)))
        for earlier in rows:
            when = getdate(earlier.payment_date)
            if when < day and (earlier.interest or 0) > 0 and when not in done:
                frappe.throw(_("Спочатку нарахуйте відсотки за період {0}").format(form.fmt(when)))
        if not (row.interest or 0) > 0:
            frappe.throw(_("За цей період відсотків немає"))
        # the interest is the schedule's, never the document's own
        self.amount = form.interest_on(self.lease, day)
        if self.posting_date and getdate(self.posting_date) < day:
            frappe.throw(_("Дата документа раніше дати платежу за графіком"))
