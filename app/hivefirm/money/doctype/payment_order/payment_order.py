# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Payment Order document, «Платіжне доручення» (GRO-014): structure, numbering, rights.

Field behaviour, checks and states are added by GRO-200…GRO-211. The document is not submittable and makes no movements.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ПД"

# GRO-206: the kinds that carry a table and the fields that belong to one kind only
ROW_KINDS = ("supplier_payment", "customer_refund")
TAX_KIND = "tax_payment"
KIND_ONLY_FIELDS = {"payroll_sheet": "payroll", "loan_contract": "loan_repayment"}
LABELS = {
    "organization": "Організація",
    "bank_account": "Банківський рахунок платника",
    "operation_kind": "Вид операції",
    "cash_flow_item": "Стаття руху грошових коштів",
    "counterparty_bank_account": "Банківський рахунок отримувача",
    "payment_purpose": "Призначення платежу",
    "payment_priority": "Черговість платежу",
    "counterparty": "Контрагент",
    "payroll_sheet": "Відомість",
    "loan_contract": "Договір кредиту",
}
ALWAYS_MANDATORY = (
    "organization",
    "bank_account",
    "operation_kind",
    "cash_flow_item",
    "counterparty_bank_account",
    "payment_purpose",
    "payment_priority",
)


class PaymentOrder(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def _set_defaults(self):
        # an empty mandatory Select stays empty (and fails as mandatory) instead of taking its first option
        empty = [row for row in self.get("taxes") or [] if not row.get("charge_kind")]
        super()._set_defaults()
        for row in empty:
            row.charge_kind = None

    def validate(self):
        # the closed period is not checked: the document is not posted (docs, «Дата»)
        self.clear_foreign_fields()
        self.check_mandatory_fields()
        self.check_account()
        self.check_counterparty_account()
        self.check_rows()
        self.check_amounts()
        self.check_payment_limit()

    def clear_foreign_fields(self):
        """Fields and tables that do not belong to the kind are cleared without a message."""
        kind = self.get("operation_kind")
        for field, owner in KIND_ONLY_FIELDS.items():
            if kind != owner:
                self.set(field, None)
        if kind not in ROW_KINDS:
            self.set("payment_details", [])
        if kind != TAX_KIND:
            self.set("taxes", [])

    def check_mandatory_fields(self):
        kind = self.get("operation_kind")
        required = list(ALWAYS_MANDATORY)
        if kind != "other":
            required.append("counterparty")
        for field, owner in KIND_ONLY_FIELDS.items():
            if kind == owner:
                required.append(field)
        for field in required:
            if self.get(field) in (None, ""):
                frappe.throw(f"Не заповнено поле „{LABELS[field]}“", frappe.MandatoryError)

    def check_account(self):
        """The currency of the document is the currency of the payer's account."""
        currency = frappe.db.get_value("Bank Account", self.bank_account, "currency")
        if self.get("currency") and currency and self.currency != currency:
            frappe.throw("Валюта документа має збігатися з валютою рахунку")

    def check_counterparty_account(self):
        """The account of the receiver belongs to the counterparty and its IBAN is correct."""
        from hivefirm.core.localization import validate_iban

        account = frappe.db.get_value(
            "Bank Account", self.counterparty_bank_account, ["owner", "owner_type", "iban"], as_dict=True
        )
        if not account:
            return
        if self.get("counterparty") and (account.owner_type != "counterparty" or account.owner != self.counterparty):
            frappe.throw("Рахунок не належить контрагенту")
        try:
            validate_iban(account.iban)
        except Exception:
            frappe.throw("Некоректний IBAN")

    def _amount(self):
        return round(float(self.get("document_amount") or 0), 2)

    def check_amounts(self):
        """document_amount > 0; for the kinds with a table it equals the total of the table."""
        if self._amount() <= 0:
            frappe.throw("Сума документа має бути більшою за нуль")
        kind = self.get("operation_kind")
        if kind in ROW_KINDS:
            total = sum(float(row.get("payment_amount") or 0) for row in self.get("payment_details") or [])
        elif kind == TAX_KIND:
            total = sum(float(row.get("amount") or 0) for row in self.get("taxes") or [])
        else:
            return
        if round(total, 2) != self._amount():
            frappe.throw("Сума документа не дорівнює сумі розшифровки платежу")

    def check_payment_limit(self):
        """The payment limit of the account; 0 means no limit."""
        limit = round(float(frappe.db.get_value("Bank Account", self.bank_account, "payment_limit") or 0), 2)
        if limit > 0 and self._amount() > limit:
            frappe.throw(f"Сума перевищує ліміт платежу рахунку ({limit:.2f})")

    def check_rows(self):
        if self.get("operation_kind") not in ROW_KINDS:
            return
        from hivefirm.money.doctype.cash_payment.cash_payment_form import is_vat_payer

        payer = is_vat_payer(self.get("organization"), self.get("posting_date") or frappe.utils.today())
        for row in self.get("payment_details") or []:
            if not row.get("contract"):
                frappe.throw(f"У рядку {row.idx} не вибрано договір")
            amount = float(row.get("payment_amount") or 0)
            if amount <= 0:
                frappe.throw(f"Сума платежу в рядку {row.idx} має бути більшою за нуль")
            if payer and not row.get("vat_rate"):
                frappe.throw(f"Не вибрано ставку ПДВ у рядку {row.idx}")
            if not 0 <= float(row.get("vat_amount") or 0) <= amount:
                frappe.throw(f"ПДВ у рядку {row.idx} має бути від нуля до суми платежу")

    def before_insert(self):
        self.owner = frappe.session.user
