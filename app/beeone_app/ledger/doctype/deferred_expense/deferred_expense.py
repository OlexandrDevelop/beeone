# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Deferred Expense, «Витрати майбутніх періодів» (T-2868): the reference of the expenses on 39 and their schedule.

Source: docs/бухоблік/витрати-майбутніх-періодів.md (П(С)БО 16 п. 6–7). The rule of the schedule and the closing entries are
in beeone_app/ledger/postings/deferred_expense.py.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_months, flt, get_last_day, getdate

MAX_MONTHS = 600


class DeferredExpense(Document):
    def validate(self):
        if flt(self.amount) <= 0:
            frappe.throw(_("Сума витрат майбутніх періодів має бути більшою за нуль"))
        if not self.start_date:
            return
        if int(self.months or 0) < 1 or int(self.months) > MAX_MONTHS:
            frappe.throw(_("Кількість місяців списання має бути від 1 до {0}").format(MAX_MONTHS))
        self.end_date = get_last_day(add_months(getdate(self.start_date), int(self.months) - 1))
        self.check_not_used()

    def check_not_used(self):
        """The terms of an element already put on 39 by a document are not changed."""
        if self.is_new():
            return
        before = self.get_doc_before_save()
        if not before:
            return
        changed = (flt(before.amount) != flt(self.amount)) or (before.organization != self.organization)
        if not changed:
            return
        from beeone_app.ledger.postings.deferred_expense import sources

        if sources(self.name):
            frappe.throw(_("Витрати майбутніх періодів уже віднесено на рахунок 39 документом: суму й організацію не змінюють"))
