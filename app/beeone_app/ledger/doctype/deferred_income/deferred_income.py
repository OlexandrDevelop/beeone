# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Deferred Income document, «Доходи майбутніх періодів» (T-2867): a prepayment for services of several
periods (a subscription, a rent in advance) goes to the account 69 (Дт 36 Кт 69); the closing step К1 moves it to 703 month
by month by the schedule (П(С)БО 15 п. 5, 10; docs/бухоблік/доходи-майбутніх-періодів.md).

Posting: the rule ДМП-1 (`beeone_app.ledger.postings.services_deferred_income`). The monthly transfer is written by К1.
"""

import frappe
from frappe import _
from frappe.utils import get_first_day, getdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.ledger.postings import services_deferred_income as logic

DEFAULT_PREFIX = "ДМП"
DOCTYPE = "Deferred Income"
CLOSING = "Ledger Period Closing"


def check_contract(doc):
    """The contract is a customer one, of the counterparty and the organization, in the accounting currency."""
    from beeone_app.ledger.postings import common as c

    values = frappe.db.get_value(
        "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind", "settlement_currency"], as_dict=True
    )
    if not values:
        return
    if values.counterparty != doc.counterparty:
        frappe.throw(_("Договір {0} належить іншому контрагенту").format(doc.contract))
    if values.organization and values.organization != doc.organization:
        frappe.throw(_("Договір {0} належить іншій організації").format(doc.contract))
    if values.contract_kind != "with_customer":
        frappe.throw(_("Доходи майбутніх періодів ведуться за договором з покупцем"))
    if c.is_foreign(values.settlement_currency):
        frappe.throw(_("Договір у валюті: доходи майбутніх періодів ведуться лише в валюті обліку"))


def closed_month(doc):
    """The first closed month the schedule already touches (a posted period closing of the month or later), or None."""
    first = get_first_day(getdate(doc.start_month))
    found = frappe.get_all(
        CLOSING,
        filters={"organization": doc.organization, "docstatus": 1, "period": [">=", first]},
        pluck="period",
        order_by="period",
        limit=1,
    )
    return found[0] if found else None


class DeferredIncome(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def validate(self):
        if not (self.start_month and self.organization):
            return
        self.start_month = get_first_day(getdate(self.start_month))
        if not self.amount or self.amount <= 0:
            frappe.throw(_("Сума передоплати має бути більше нуля"))
        if int(self.months or 0) < 2:
            frappe.throw(_("Доходи майбутніх періодів розподіляються принаймні на два місяці"))
        if int(self.months) > 600:
            frappe.throw(_("Кількість місяців не більша за 600"))
        self.monthly_amount = float(logic.monthly_amount(self.amount, self.months))
        check_contract(self)

    def before_cancel(self):
        month = closed_month(self)
        if month:
            frappe.throw(_("Закриття періоду {0} уже переносить цей дохід: спершу скасуйте закриття").format(month))
