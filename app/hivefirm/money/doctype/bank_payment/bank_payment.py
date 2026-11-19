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
        self.check_period_open()
        check_kind_allowed(self)
        self.check_account()
        self.check_rate()
        check_counterparty_fields(self)

    # ------------------------------------------------------------ GRO-165: checks of the posting and the closed period

    def check_period_open(self):
        """The date is not in a closed period (save, posting, cancelling); a user with an exception role of the lock passes."""
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
            frappe.throw("Дата документа в закритому періоді")

    def before_submit(self):
        from hivefirm.money.doctype.bank_payment.bank_payment_form import TABLES

        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")
        self.check_period_open()
        for table, kinds in TABLES.items():
            if self.get("operation_kind") in kinds:
                rows = self.get(table) or []
                if not rows:
                    frappe.throw("Не заповнено розшифровку платежу")
                field = "amount" if table == "taxes" else "payment_amount"
                total = round(sum(float(row.get(field) or 0) for row in rows), 2)
                if total != round(float(self.get("document_amount") or 0), 2):
                    frappe.throw("Сума документа не дорівнює сумі розшифровки")
        self.check_account_balance()

    def before_cancel(self):
        self.check_period_open()

    def check_account_balance(self):
        """The balance of the account at the moment of the document (earlier posted documents) covers the amount.

        Same control as `hivefirm.money.balances` (register Cash Balance, GRO-004): the role «Керівник» holds the right
        «Проводити з від'ємними залишками грошей» and posts with a negative balance.
        """
        from frappe.beeone.registers import posting

        from hivefirm.money.balances import allow

        amount = round(float(self.get("document_amount") or 0), 2)
        if not self.bank_account or amount <= 0 or allow():
            return
        moment = posting.document_moment(self)
        balance = round(
            float(
                frappe.db.sql(
                    """select coalesce(sum(amount_currency), 0) from `tabCash Balance`
                    where organization = %(organization)s and cash_kind = 'bank' and cash_account = %(account)s
                    and currency = %(currency)s and registrar != %(name)s
                    and (posting_date < %(date)s or (posting_date = %(date)s and coalesce(posting_time, '00:00:00') <= %(time)s))""",
                    {
                        "organization": self.organization,
                        "account": self.bank_account,
                        "currency": self.currency,
                        "name": self.name or "",
                        "date": moment.date,
                        "time": moment.time,
                    },
                )[0][0]
                or 0
            ),
            2,
        )
        if amount > balance:
            title = frappe.db.get_value("Bank Account", self.bank_account, "title") or self.bank_account
            frappe.throw(f"Недостатньо коштів на рахунку „{title}“: залишок {balance:.2f}, потрібно {amount:.2f}")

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
