# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Loan Interest Accrual document, «Нарахування відсотків за кредитами» (GRO-340): structure, numbering, rights.

Field reactions and the A1 calculation are in loan_interest_accrual_form.py (GRO-341); checks on save and posting are in this controller (GRO-342).
Source: docs/гроші/нарахування-відсотків-за-кредитами.md (Нумерація і дата; Поля шапки; Табличні частини; Права).
"""

import frappe
from frappe import _
from frappe.beeone.registers import posting
from frappe.utils import flt, get_first_day, getdate

from hivefirm.money.doctype.loan_interest_accrual import loan_interest_accrual_form as form
from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "НВ"
MONTHS = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
)


class LoanInterestAccrual(HiveFirmDocument):
    def autoname(self):
        # default rule: НВ-2026-00001, the counter restarts every year per organization
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        # `amount` and `total_amount` are derived: never trust the values from the client
        for row in self.get("loans") or []:
            form.recalc_amount(self, row)
        form.calc_total(self)
        self.validate_checks()

    def validate_checks(self):
        self.check_date()
        self.check_item()
        self.check_rows()

    def check_date(self):
        if not self.posting_date:
            return
        day = getdate(self.posting_date)
        if day != form.month_end(day):
            frappe.throw(_("Відсотки нараховуються на останній день місяця"), frappe.ValidationError)
        posting.check_period_lock(self)

    def check_item(self):
        if self.income_expense_item and frappe.db.get_value(
            "Income Expense Item", self.income_expense_item, "item_kind"
        ) not in (None, "expense"):
            frappe.throw(
                _("Стаття «{0}» не є статтею витрат").format(self.income_expense_item), frappe.ValidationError
            )

    def accrued_by(self, loan):
        """Name of another posted accrual of the loan in the month of the document, or None."""
        first, last = get_first_day(getdate(self.posting_date)), form.month_end(self.posting_date)
        rows = frappe.db.sql(
            """select a.name from `tabLoan Interest Accrual` a
            join `tabLoan Interest Accrual Row` r on r.parent = a.name and r.parenttype = 'Loan Interest Accrual'
            where a.docstatus = 1 and a.organization = %s and a.posting_date between %s and %s
            and r.loan = %s and a.name != %s order by a.posting_date, a.name limit 1""",
            (self.organization, first, last, loan, self.name or ""),
        )
        return rows[0][0] if rows else None

    def check_rows(self):
        seen = set()
        day = getdate(self.posting_date) if self.posting_date else None
        for number, row in enumerate(self.get("loans") or [], 1):
            if not row.loan:
                continue
            if frappe.db.get_value("Loan", row.loan, "organization") != self.organization:
                frappe.throw(_("Рядок {0}: кредит належить іншій організації").format(number), frappe.ValidationError)
            if row.loan in seen:
                frappe.throw(_("Рядок {0}: кредит уже є в документі").format(number), frappe.ValidationError)
            seen.add(row.loan)
            if day:
                other = self.accrued_by(row.loan)
                if other:
                    frappe.throw(
                        _("Рядок {0}: відсотки за {1} уже нараховано документом {2}").format(
                            number, f"{MONTHS[day.month - 1]} {day.year}", other
                        ),
                        frappe.ValidationError,
                    )
            if flt(row.amount_currency) < 0:
                frappe.throw(
                    _("Рядок {0}: сума відсотків не може бути від'ємною").format(number), frappe.ValidationError
                )

    def before_submit(self):
        """Rows with zero interest are dropped; the table must not stay empty."""
        rows = [row for row in self.get("loans") or [] if flt(row.amount_currency)]
        self.set("loans", rows)
        for number, row in enumerate(rows, 1):
            row.idx = number
        form.calc_total(self)
        if not rows:
            frappe.throw(_("Заповніть кредити і позики"), frappe.ValidationError)
