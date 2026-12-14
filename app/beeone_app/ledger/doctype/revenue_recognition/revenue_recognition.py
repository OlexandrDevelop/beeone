# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Revenue Recognition document, «Визнання доходу за ступенем завершеності» (T-2867): the revenue of a
long service contract on the balance date is recognized by the degree of completion of the operation (П(С)БО 15 п. 10), found
by the share of the works (services) done or by the share of the costs incurred (п. 11).

revenue since the start = contract price × degree of completion; the revenue of the period = that − the revenue of the contract
booked before (earlier recognitions and the part of the acts they do not cover). The act of the contract does not post
the recognized revenue again: АВР-1 leaves it out (`absorbed_by_act`).
Posting: the rule ВД-1 (`beeone_app.ledger.postings.services_deferred_income`).
Source: docs/бухоблік/доходи-майбутніх-періодів.md («Визнання доходу за ступенем завершеності»).
"""

import frappe
from frappe import _
from frappe.utils import get_last_day, getdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.ledger.doctype.deferred_income.deferred_income import check_contract
from beeone_app.ledger.postings import services_deferred_income as logic

DEFAULT_PREFIX = "ВДЗ"
DOCTYPE = "Revenue Recognition"


def recalc(doc):
    """Degree of completion, revenue since the start, revenue booked before and the revenue of the period."""
    doc.completion_percent = float(logic.completion_percent(doc.done_amount, doc.total_amount))
    cumulative = logic.cumulative_revenue(doc.contract_amount, doc.completion_percent)
    doc.cumulative_revenue = float(cumulative)
    before = logic.recognized_before(doc.organization, doc.contract, doc.posting_date, exclude=doc.get("name"))
    doc.previous_revenue = float(before)
    doc.amount = float(max(cumulative - before, 0))


class RevenueRecognition(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        if not (self.organization and self.posting_date and self.contract):
            return
        if getdate(self.posting_date) != getdate(get_last_day(getdate(self.posting_date))):
            frappe.throw(_("Дохід визнається на дату балансу — останній день місяця"))
        if not self.contract_amount or self.contract_amount <= 0:
            frappe.throw(_("Ціна договору має бути більше нуля"))
        if not self.total_amount or self.total_amount <= 0:
            frappe.throw(_("Загальний обсяг (витрати) має бути більше нуля"))
        if (self.done_amount or 0) < 0 or self.done_amount > self.total_amount:
            frappe.throw(_("Виконане не може бути від'ємним або перевищувати загальний обсяг"))
        check_contract(self)
        recalc(self)

    def before_submit(self):
        recalc(self)
        if self.amount <= 0:
            frappe.throw(_("За період немає доходу для визнання: ступінь завершеності не зросла"))

    def before_cancel(self):
        later = frappe.get_all(
            DOCTYPE,
            filters={
                "organization": self.organization, "contract": self.contract, "docstatus": 1, "name": ["!=", self.name],
                "posting_date": [">", self.posting_date],
            },
            pluck="name",
            limit=1,
        )
        if later:
            frappe.throw(_("Є пізніше визнання {0}: спершу скасуйте його").format(later[0]))
