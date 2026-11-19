# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Bank Receipt document, «Надходження на рахунок» (GRO-012): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-140…GRO-153.
GRO-146: the checks of the save (`validate`) and of the posting (`before_submit`, `before_cancel`); the filters of the
choices are GRO-140…GRO-145, the totals and the checks of the rows are in `bank_receipt_form`.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "НР"

# the mandatory header fields (always) and by kind; the labels are the field names of the document
LABELS = {
    "organization": "Організація",
    "bank_account": "Банківський рахунок",
    "operation_kind": "Вид операції",
    "cash_flow_item": "Стаття руху грошових коштів",
    "counterparty": "Контрагент",
    "acquiring_terminal": "Договір еквайрингу",
    "cash_box": "Каса",
    "currency_account": "Валютний рахунок",
    "loan_contract": "Договір кредиту",
    "income_expense_item": "Стаття доходів і витрат",
    "business_line": "Напрям діяльності",
}
MANDATORY = ("organization", "bank_account", "operation_kind", "cash_flow_item")
KIND_MANDATORY = {
    "counterparty": ("customer_payment", "supplier_refund", "loan_received"),
    "acquiring_terminal": ("from_acquirer",),
    "cash_box": ("collection",),
    "currency_account": ("currency_sale",),
    "loan_contract": ("loan_received",),
    "income_expense_item": ("other",),
    "business_line": ("other",),
}
# the links of the header that are refused when they point to an element marked for deletion
MARKABLE = ("bank_account", "counterparty", "counterparty_bank_account", "acquiring_terminal", "cash_box", "currency_account", "loan_contract", "cash_flow_item", "income_expense_item", "business_line")


class BankReceipt(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def check_permission(self, permtype="write", *args, **kwargs):
        """A posted document is not deleted; the platform text is replaced with the HiveFirm one."""
        if permtype == "delete" and self.docstatus == 1:
            frappe.throw("Спочатку скасуйте проведення")
        return super().check_permission(permtype, *args, **kwargs)

    def on_trash(self):
        if self.docstatus == 1:
            frappe.throw("Спочатку скасуйте проведення")

    # ------------------------------------------------------------ the checks of the save

    def validate(self):
        self.check_organization_access()
        self.clear_foreign_fields()
        self.check_mandatory()
        self.check_marked_references()
        self.check_account()
        self.check_date()
        self.check_rate_values()
        self.check_rate()
        self.check_statement_line()
        self.check_amount()

    def check_organization_access(self):
        from hivefirm.money.doctype.cash_receipt.cash_receipt_form import _allowed_organizations

        allowed = _allowed_organizations()
        if self.get("organization") and allowed is not None and self.organization not in allowed:
            frappe.throw("Немає доступу до організації", frappe.PermissionError)

    def clear_foreign_fields(self):
        """The fields and the tables that do not belong to the operation kind are cleared silently."""
        from hivefirm.money.doctype.bank_receipt.bank_receipt_form import KIND_FIELDS, TABLES

        kind = self.get("operation_kind")
        for fieldname, kinds in KIND_FIELDS.items():
            if kind not in kinds:
                self.set(fieldname, None)
        for table, kinds in TABLES.items():
            if kind not in kinds:
                self.set(table, [])

    def check_mandatory(self):
        def missing(fieldname):
            frappe.throw(f"Не заповнено поле „{LABELS[fieldname]}“", frappe.MandatoryError)

        for fieldname in MANDATORY:
            if not self.get(fieldname):
                missing(fieldname)
        for fieldname, kinds in KIND_MANDATORY.items():
            if self.operation_kind in kinds and not self.get(fieldname):
                missing(fieldname)
        if not self.get("posting_date"):
            frappe.throw("Не заповнено поле „Дата“", frappe.MandatoryError)

    def check_marked_references(self):
        """A new or changed reference to an element marked for deletion is refused."""
        meta = frappe.get_meta(self.doctype)
        for fieldname in MARKABLE:
            value = self.get(fieldname)
            if not value or not (self.is_new() or self.has_value_changed(fieldname)):
                continue
            doctype = meta.get_field(fieldname).options
            if frappe.get_meta(doctype).has_field("deletion_mark") and frappe.db.get_value(doctype, value, "deletion_mark"):
                frappe.throw(f"Елемент „{value}“ позначено на видалення")

    def check_account(self):
        """The account is of the organization, open, and the document currency is the account currency."""
        account = frappe.db.get_value("Bank Account", self.bank_account, ["owner", "is_closed", "currency"], as_dict=True)
        if not account:
            return
        if account.owner != self.organization:
            frappe.throw(f"Рахунок „{self.bank_account}“ не належить організації")
        if account.is_closed and (self.is_new() or self.has_value_changed("bank_account")):
            frappe.throw("Рахунок закрито")
        if self.get("currency") and account.currency and self.currency != account.currency:
            frappe.throw("Валюта документа має збігатися з валютою рахунку")

    def check_date(self):
        # the date of the opening of the account is not stored on a Bank Account: there is nothing to compare with
        self.check_period_open()

    def check_period_open(self):
        """The date is not in a closed period (save, posting, cancelling); a user with an exception role of the lock passes."""
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
            frappe.throw("Дата документа в закритому періоді")

    def check_rate_values(self):
        """The rate is above zero and the multiplicity is at least 1; the accounting currency without a rate gets 1 / 1."""
        from hivefirm.company.settings import get_setting

        rate, multiplicity = self.get("exchange_rate"), self.get("exchange_multiplicity")
        if self.get("currency") and self.currency == get_setting("accounting_currency") and not rate and not multiplicity:
            self.exchange_rate = self.exchange_multiplicity = 1
            return
        if float(rate or 0) <= 0 or int(multiplicity or 0) < 1:
            frappe.throw("Курс і кратність мають бути більшими за нуль")

    def check_rate(self):
        """А1: a foreign currency needs a rate on or before the document date."""
        from hivefirm.company.settings import get_setting
        from hivefirm.money.doctype.cash_payment.cash_payment_form import get_rate

        if not get_setting("accounting_currency") or not self.get("currency"):
            return
        if not get_rate(self.currency, self.posting_date):
            frappe.throw(f"Не задано курс валюти {self.currency} на {str(self.posting_date)[:10]}")

    def other_posted_with_statement_line(self):
        """The name of another posted document that holds the statement line of this one, if any."""
        line = self.get("statement_line")
        for doctype in ("Bank Receipt", "Bank Payment"):
            if not frappe.get_meta(doctype).has_field("statement_line"):
                continue
            filters = {"statement_line": line, "docstatus": 1}
            if doctype == self.doctype:
                filters["name"] = ["!=", self.name or ""]
            found = frappe.get_all(doctype, filters=filters, pluck="name", limit=1)
            if found:
                return found[0]
        return None

    def check_statement_line(self):
        if not self.get("statement_line"):
            return
        other = self.other_posted_with_statement_line()
        if other:
            frappe.throw(f"Рядок виписки вже використано документом {other}")

    def check_amount(self):
        if float(self.get("document_amount") or 0) <= 0:
            frappe.throw("Сума документа має бути більшою за нуль")

    # ------------------------------------------------------------ the checks of the posting

    def before_submit(self):
        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")
        self.check_period_open()
        self.check_statement_line()
        self.check_details()
        self.check_statement_amount()
        self.warn_supplier_refund()

    def before_cancel(self):
        self.check_period_open()

    def check_details(self):
        """The tables of the kind are filled and their sum is the amount of the document."""
        from hivefirm.money.doctype.bank_receipt.bank_receipt_form import TABLES

        kind = self.get("operation_kind")
        if kind == "from_acquirer":
            from hivefirm.company.settings import get_setting

            if not self.get("acquiring_details") or not get_setting("use_acquiring"):
                frappe.throw("Не заповнено розшифровку еквайрингу")
        elif kind in TABLES["payment_details"] and not self.get("payment_details"):
            frappe.throw("Не заповнено розшифровку платежу")
        for table, field in (("payment_details", "payment_amount"), ("acquiring_details", "credited_amount")):
            if kind in TABLES[table]:
                total = round(sum(float(row.get(field) or 0) for row in self.get(table) or []), 2)
                if total != round(float(self.get("document_amount") or 0), 2):
                    frappe.throw("Сума документа не дорівнює сумі розшифровки")

    def check_statement_amount(self):
        """A document made from a statement line has the amount of the line; a difference blocks the posting."""
        if not self.get("statement_line"):
            return
        amount = frappe.db.get_value("Bank Statement Line", self.statement_line, "amount")
        if amount is not None and round(abs(float(amount)), 2) != round(float(self.get("document_amount") or 0), 2):
            frappe.throw("Сума документа не дорівнює сумі рядка виписки")

    def warn_supplier_refund(self):
        """A refund above what was paid to the supplier is only a warning: the supplier may return an advance."""
        from hivefirm.money.doctype.cash_receipt.cash_receipt import CashReceipt

        if self.get("operation_kind") != "supplier_refund":
            return
        totals = {}
        for row in self.get("payment_details") or []:
            if row.get("contract"):
                totals[row.contract] = totals.get(row.contract, 0) + float(row.get("settlement_amount") or 0)
        for contract, amount in totals.items():
            if round(amount, 2) > round(CashReceipt.paid_to_supplier(self, contract), 2):
                frappe.msgprint("Сума повернення більша за сплачене постачальнику", indicator="orange")
                return

    def make_movements(self):
        return {}
