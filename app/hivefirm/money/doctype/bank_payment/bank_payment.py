# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Bank Payment document, «Списання з рахунку» (GRO-013): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-160…GRO-174.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "СР"


class BankPayment(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def _set_defaults(self):
        # the first option of a Select is put into an empty value; for the mandatory column «Вид розрахунку з
        # бюджетом» this would silently choose «Єдиний податок», so an empty value stays empty and fails as mandatory
        empty = [row for row in self.get("taxes") or [] if not row.get("charge_kind")]
        super()._set_defaults()
        for row in empty:
            row.charge_kind = None

    def validate(self):
        from hivefirm.money.doctype.bank_payment.bank_payment_form import check_counterparty_fields, check_kind_allowed

        if not self.posting_date:
            frappe.throw("Не заповнено поле „Дата“")
        check_kind_allowed(self)
        self.check_account()
        self.check_rate()
        check_counterparty_fields(self)

    def check_account(self):
        """The account is of the organization, open, and the document currency is the account currency."""
        if not self.bank_account:
            return
        account = frappe.db.get_value("Bank Account", self.bank_account, ["owner", "is_closed", "currency"], as_dict=True)
        if not account:
            return
        if self.organization and account.owner != self.organization:
            frappe.throw("Рахунок не належить організації")
        if account.is_closed and (self.is_new() or self.has_value_changed("bank_account")):
            frappe.throw("Рахунок закрито")
        if self.currency and account.currency and self.currency != account.currency:
            frappe.throw("Валюта документа має збігатися з валютою рахунку")

    def check_rate(self):
        """А1: a foreign currency needs a rate on or before the document date."""
        from hivefirm.company.settings import get_setting
        from hivefirm.money.doctype.cash_payment.cash_payment_form import get_rate

        if not get_setting("accounting_currency") or not self.currency:
            return
        if not get_rate(self.currency, self.posting_date):
            frappe.throw(f"Не задано курс валюти {self.currency} на {str(self.posting_date)[:10]}")

    def before_insert(self):
        # a number is unique: an existing one is never taken over (the next number is given by the numbering)
        if self.name and frappe.db.exists(self.doctype, self.name):
            frappe.throw(f"Документ з номером {self.name} уже існує")
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def make_movements(self):
        return {}
