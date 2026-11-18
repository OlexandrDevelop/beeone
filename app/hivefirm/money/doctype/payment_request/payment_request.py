# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Payment Request document, «Заявка на витрачання коштів» (GRO-017): structure, numbering, rights.

Field behaviour, checks, states, movements and «paid» are added by GRO-230…GRO-240.
GRO-233: checks of the save and the posting (mandatory fields, amount, payment date, rate, closed period, contract, number).
"""

import frappe
from frappe.beeone import numbering as platform_numbering
from frappe.beeone.registers import posting

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ЗВ"
DEFAULT_DIGITS = 5

# GRO-233: the mandatory header fields; the labels are the field names of the document
LABELS = {
    "organization": "Організація",
    "requester": "Ініціатор",
    "counterparty": "Контрагент",
    "contract": "Договір",
    "cash_kind": "Форма оплати",
    "cash_box": "Каса",
    "bank_account": "Банківський рахунок",
    "currency": "Валюта",
    "cash_flow_item": "Стаття руху грошових коштів",
    "payment_date": "Дата платежу",
}
MANDATORY = ("organization", "requester", "counterparty", "contract", "cash_kind", "currency", "cash_flow_item", "payment_date")
SOURCE_FIELD = {"cash": "cash_box", "bank": "bank_account"}
MESSAGE_PERIOD = "Дата документа в закритому періоді"


class PaymentRequest(HiveFirmDocument):
    def autoname(self):
        if platform_numbering.get_setting_for(self):
            self.name = name_for(self, DEFAULT_PREFIX)
            return
        # default rule: ЗВ-2026-00001, the counter restarts every year
        year = frappe.utils.getdate(self.posting_date).strftime("%Y")
        self.name = platform_numbering.next_name(
            f"{DEFAULT_PREFIX}-{year}",
            DEFAULT_DIGITS,
            reset=platform_numbering.RESET_NEVER,
            separator="-",
            ref_doctype=self.doctype,
        )

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    # ------------------------------------------------------------ GRO-233: checks of the save and the posting

    def validate(self):
        self.check_mandatory_header()
        self.check_amount()
        self.check_payment_date()
        self.check_rate_values()
        self.check_period_open()
        self.check_contract()
        self.check_number()

    def before_submit(self):
        self.check_period_open()

    def before_cancel(self):
        self.check_period_open()

    def check_mandatory_header(self):
        names = list(MANDATORY)
        source = SOURCE_FIELD.get(self.get("cash_kind"))
        if source:
            names.append(source)
        for fieldname in names:
            if not self.get(fieldname):
                frappe.throw(f"Не заповнено поле „{LABELS[fieldname]}“", frappe.MandatoryError)

    def check_amount(self):
        amount = frappe.utils.flt(self.get("document_amount"))
        if amount <= 0:
            frappe.throw("Сума заявки має бути більшою за нуль")
        if amount < frappe.utils.flt(self.get("paid_amount")):
            frappe.throw("Сума менша за вже оплачену")

    def check_payment_date(self):
        if self.get("posting_date") and frappe.utils.getdate(self.payment_date) < frappe.utils.getdate(self.posting_date):
            frappe.throw("Дата платежу не може бути раніше дати заявки")

    def check_rate_values(self):
        if frappe.utils.flt(self.get("exchange_rate")) <= 0:
            frappe.throw("Курс має бути більшим за нуль")
        if frappe.utils.cint(self.get("exchange_multiplicity")) < 1:
            frappe.throw("Кратність має бути не меншою за 1")

    def check_period_open(self):
        if posting.period_locked(self):
            frappe.throw(MESSAGE_PERIOD)

    def check_contract(self):
        values = frappe.db.get_value(
            "Counterparty Contract", self.contract, ["counterparty", "organization"], as_dict=True
        )
        if not values or values.counterparty != self.counterparty or (
            values.organization and values.organization != self.organization
        ):
            frappe.throw("Договір не належить контрагенту")

    def check_number(self):
        """The number is unique within the organization and the year (the name is the number)."""
        if self.is_new() and self.get("name") and frappe.db.exists(self.doctype, self.name):
            frappe.throw(f"Заявка з номером {self.name} уже існує")

    def make_movements(self):
        return {}
