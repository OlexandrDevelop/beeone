# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Bank Receipt document, «Надходження на рахунок» (GRO-012): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-140…GRO-153.
GRO-146: the checks of the save (`validate`) and of the posting (`before_submit`, `before_cancel`); the filters of the
choices are GRO-140…GRO-145, the totals and the checks of the rows are in `bank_receipt_form`.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.money import settlement_account
from beeone_app.money import operation_kinds
from beeone_app.payroll import pfu_settlements

DEFAULT_PREFIX = "НР"

# GRO-147, GRO-148: the registers the document writes
MOVEMENT_REGISTERS = [
    "Cash Balance",
    "Customer Settlements",
    "Supplier Settlements",
    "Payment Calendar",
    "Invoices for Payment Register",
    "Acquiring Settlements",
    "Delivery Settlements",
    "Income Expense",
    "Income Expense Cash Basis",
    "VAT First Event",
    "Tax Book Entry",
    "Management Entry",
]
FAR_DATE = "9999-12-31"


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; keeps registers declared by other parts)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = list(meta.movement_registers("Bank Receipt"))
    wanted = [name for name in MOVEMENT_REGISTERS if frappe.db.exists("Register", name)]
    wanted += [name for name in current if name not in wanted]
    if "Cash Balance" not in wanted or wanted == current:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Bank Receipt", wanted)


def on_doctype_update():
    ensure_movement_registers()

# the mandatory header fields (always) and by kind; the labels are the field names of the document
LABELS = {
    "organization": "Організація",
    "bank_account": "Банківський рахунок",
    "operation_kind": "Вид операції",
    "cash_flow_item": "Стаття руху грошових коштів",
    "counterparty": "Контрагент",
    "acquiring_terminal": "Договір еквайрингу",
    "delivery_provider": "Служба доставки",
    "cash_box": "Каса",
    "currency_account": "Валютний рахунок",
    "loan_contract": "Договір кредиту",
    "income_expense_item": "Стаття доходів і витрат",
    "business_line": "Напрям діяльності",
    "sick_leave": "Лікарняний (заява-розрахунок ПФУ)",
}
MANDATORY = ("organization", "bank_account", "operation_kind", "cash_flow_item")
KIND_MANDATORY = {
    "counterparty": ("customer_payment", "supplier_refund", "loan_received", "pfu_reimbursement"),
    "acquiring_terminal": ("from_acquirer",),
    "delivery_provider": ("from_delivery_service",),
    "cash_box": ("collection",),
    "currency_account": ("currency_sale",),
    "loan_contract": ("loan_received",),
    "income_expense_item": ("other",),
    "business_line": ("other",),
}
# the links of the header that are refused when they point to an element marked for deletion
MARKABLE = ("bank_account", "counterparty", "counterparty_bank_account", "acquiring_terminal", "cash_box", "currency_account", "loan_contract", "cash_flow_item", "income_expense_item", "business_line")


# GRO-153: the list form. The browser list (bank_receipt_list.js) follows this description.
LIST_COLUMNS = [
    "posting_date",
    "name",
    "operation_kind",
    "bank_account",
    "counterparty",
    "document_amount",
    "currency",
    "recognition_state",
]
LIST_FILTERS = ["period", "bank_account", "operation_kind", "counterparty", "created_from_statement"]
LIST_ORDER_BY = "posting_date desc, posting_time desc, name desc"


@frappe.whitelist()
def list_settings():
    """The columns, the filters and the default sort of the list (GRO-153), so that they are testable without a browser."""
    return {
        "columns": list(LIST_COLUMNS),
        "filters": list(LIST_FILTERS),
        "order_by": LIST_ORDER_BY,
        "sort": {"field": "posting_date", "order": "desc"},
    }


@frappe.whitelist()
def pick_invoices(doc):
    """«Підбір рахунків на оплату» (GRO-153): the rows of the posted invoices of the counterparty with a balance above zero.

    Only for `customer_payment`; the invoices already in the table are not added again. The result is the list of rows
    (`invoice_type`, `invoice`, `contract`, `payment_amount` = the balance) for the form.
    """
    from beeone_app.money.doctype.cash_receipt import cash_receipt_form as _cr

    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    doc = frappe.get_doc(doc) if isinstance(doc, dict) else doc
    if doc.get("operation_kind") != "customer_payment":
        frappe.throw("Підбір рахунків на оплату доступний лише для виду „Оплата покупця“")
    if not doc.get("counterparty"):
        frappe.throw("Не заповнено поле „Контрагент“", frappe.MandatoryError)
    invoice_type = _cr.INVOICE_TYPES["customer_payment"]
    present = {r.get("invoice") for r in doc.get("payment_details") or [] if r.get("invoice")}
    invoices = frappe.get_all(invoice_type, filters={"docstatus": 1, "counterparty": doc.counterparty}, fields=["name", "contract"])
    rows = []
    for invoice in invoices:
        if invoice.name in present:
            continue
        balance = _cr.invoice_balance(invoice.name)
        if balance > 0.005:
            rows.append(
                {
                    "invoice_type": invoice_type,
                    "invoice": invoice.name,
                    "contract": invoice.get("contract"),
                    "payment_amount": round(balance, 2),
                }
            )
    return rows

def _money(value):
    return f"{float(value):,.2f}".replace(",", " ").replace(".", ",")


class BankReceipt(BeeOneDocument):
    @property
    def document_state(self) -> str:
        """GRO-150: «Позначений на видалення» / «Проведений» / «Не проведений» (docs: Статуси)."""
        if cint(self.get("deletion_mark")):
            return _("Позначений на видалення")
        return _("Проведений") if cint(self.get("docstatus")) == 1 else _("Не проведений")

    def check_deletion_mark(self):
        """GRO-150: a posted document is marked for deletion only after the unposting."""
        if cint(self.get("deletion_mark")) and cint(self.get("docstatus")) == 1:
            frappe.throw("Спочатку скасуйте проведення")

    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def check_permission(self, permtype="write", *args, **kwargs):
        """A posted document is not deleted; the platform text is replaced with the BeeOne one."""
        if permtype == "delete" and self.docstatus == 1:
            frappe.throw("Спочатку скасуйте проведення")
        return super().check_permission(permtype, *args, **kwargs)

    def on_trash(self):
        if self.docstatus == 1:
            frappe.throw("Спочатку скасуйте проведення")

    # ------------------------------------------------------------ the checks of the save

    def validate(self):
        self.check_deletion_mark()
        self.check_organization_access()
        self.clear_foreign_fields()
        self.fill_delivery_breakdown()
        self.check_mandatory()
        self.check_marked_references()
        self.check_account()
        self.check_date()
        self.check_rate_values()
        self.check_rate()
        self.check_statement_line()
        self.check_amount()
        pfu_settlements.check_receipt(self)

    def check_organization_access(self):
        from beeone_app.money.doctype.cash_receipt.cash_receipt_form import _allowed_organizations

        allowed = _allowed_organizations()
        if self.get("organization") and allowed is not None and self.organization not in allowed:
            frappe.throw("Немає доступу до організації", frappe.PermissionError)

    def clear_foreign_fields(self):
        """The fields and the tables that do not belong to the operation kind are cleared silently."""
        from beeone_app.money.doctype.bank_receipt.bank_receipt_form import KIND_FIELDS, TABLES

        kind = operation_kinds.base_kind("Bank Receipt", self.get("operation_kind"))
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
            if operation_kinds.base_kind("Bank Receipt", self.operation_kind) in kinds and not self.get(fieldname):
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
        from beeone_app.company.settings import get_setting

        rate, multiplicity = self.get("exchange_rate"), self.get("exchange_multiplicity")
        if self.get("currency") and self.currency == get_setting("accounting_currency") and not rate and not multiplicity:
            self.exchange_rate = self.exchange_multiplicity = 1
            return
        if float(rate or 0) <= 0 or int(multiplicity or 0) < 1:
            frappe.throw("Курс і кратність мають бути більшими за нуль")

    def check_rate(self):
        """А1: a foreign currency needs a rate on or before the document date."""
        from beeone_app.company.settings import get_setting
        from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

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

    def check_exchange_duplicate(self):
        """T-3025: a «Продаж валюти» of a deal already posted by the Bank Payment «Купівля або продаж валюти» (СР-6, СР-6б,
        СР-6в, the receipt of the register) is not posted a second time, neither on the basis nor from a statement line.

        The deal is found by the organization, the date, the account credited by the payment (= the account of this receipt)
        and the credited amount (`received_amount`, else the amount of the receipt movement); `currency_account` and
        `currency_amount` are not needed: a statement line has neither.
        """
        if self.get("operation_kind") != "currency_sale":
            return
        filters = {
            "docstatus": 1,
            "operation_kind": "currency_exchange",
            "organization": self.organization,
            "posting_date": self.posting_date,
            "currency_account": self.bank_account,
        }
        if self.get("currency_account"):
            filters["bank_account"] = self.currency_account
        amount = round(float(self.get("document_amount") or 0), 2)
        for name in frappe.get_all("Bank Payment", filters=filters, pluck="name"):
            movement = frappe.get_doc("Bank Payment", name).exchange_movement()
            if movement and abs(float(movement["amount_currency"]) - amount) < 0.005:
                frappe.throw(f"Продаж валюти вже проведено списанням {name} (обидві частини обміну): надходження продублює проводки")

    def check_amount(self):
        if float(self.get("document_amount") or 0) <= 0:
            frappe.throw("Сума документа має бути більшою за нуль")

    # ------------------------------------------------------------ the checks of the posting

    def before_submit(self):
        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")
        self.check_period_open()
        self.check_statement_line()
        self.check_exchange_duplicate()
        self.check_details()
        self.check_statement_amount()
        self.check_loan_limit()
        self.warn_supplier_refund()

    def before_cancel(self):
        self.check_period_open()

    def on_submit(self):
        self.set_statement_line_state(True)
        pfu_settlements.update_claim(self.get("sick_leave"))
        self.update_delivery_waybills(False)

    def update_delivery_waybills(self, unpost):
        if self.get("operation_kind") == "from_delivery_service":
            from beeone_app.delivery import settlement

            settlement.after_receipt_posted(self, unpost)

    def on_cancel(self):
        self.update_delivery_waybills(True)
        """GRO-149: the movements are removed by the unposting; `statement_line` stays on the document, the line is
        «Розпізнана» again (a line with a counterparty is `matched`, otherwise `new`)."""
        self.set_statement_line_state(False)
        pfu_settlements.update_claim(self.get("sick_leave"))

    def on_update_after_submit(self):
        """T-2596, А7: an edit in place may change the amount or the sick leave: both claims are counted again."""
        old = self.get_doc_before_save()
        for sick_leave in {self.get("sick_leave"), old.get("sick_leave") if old is not None else None}:
            pfu_settlements.update_claim(sick_leave)

    def set_statement_line_state(self, posted):
        line = self.get("statement_line")
        if not line or not frappe.db.exists("Bank Statement Line", line):
            return
        if posted:
            values = {"line_state": "posted", "document_type": self.doctype, "document": self.name}
        else:
            values = {"document_type": None, "document": None}
            values["line_state"] = "matched" if frappe.db.get_value("Bank Statement Line", line, "counterparty") else "new"
        frappe.db.set_value("Bank Statement Line", line, values)

    def before_update_after_submit(self):
        """GRO-149, editing in place (П17): the base class reposts the document in the same transaction (the movements
        are replaced); here the period of the old and the new date and the checks of the posting are made again.
        A failed check rejects the save, so the old movements stay."""
        ensure_movement_registers()
        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")
        old = self.get_doc_before_save()
        if old is not None and old.get("posting_date") != self.get("posting_date"):
            from frappe.beeone.registers import posting

            if posting.period_locked(old):
                frappe.throw("Дата документа в закритому періоді")
        self.check_period_open()
        self.check_statement_line()
        self.check_details()
        self.check_statement_amount()
        self.check_loan_limit()

    def check_loan_limit(self):
        """GRO-336: Σ of the drawdowns of the loan with this document does not exceed the principal of the contract.
        The stored rows of this document are left out, so a repost or an edit in place counts the new amount only."""
        loan = self.get("loan")
        if self.get("operation_kind") != "loan_received" or not loan:
            return
        drawn = frappe.db.sql(
            """select coalesce(sum(document_amount), 0) from `tabBank Receipt`
            where docstatus = 1 and operation_kind = 'loan_received' and loan = %s and name != %s""",
            (loan, self.name or ""))[0][0]
        total = round(float(drawn) + float(self.get("document_amount") or 0), 2)
        principal = round(float(frappe.db.get_value("Loan", loan, "principal") or 0), 2)
        if total > principal:
            frappe.throw(f"Загальна сума отримань за кредитом {_money(total)} перевищує суму за договором {_money(principal)}")

    def fill_delivery_breakdown(self):
        """T-2788: the waybill data of the rows and the amount of the document when it is not given (Σ credited)."""
        if self.get("operation_kind") != "from_delivery_service":
            return
        from beeone_app.delivery import settlement

        for row in self.get("delivery_breakdown") or []:
            settlement.fill_breakdown_row(row)
        if not flt(self.get("document_amount")):
            self.document_amount = round(sum(flt(r.net_amount) for r in self.get("delivery_breakdown") or []), 2)

    def delivery_movements(self) -> list[dict]:
        """T-2788: «Розрахунки зі службами доставки» — the transfer of the service closes the debt by the waybills of the breakdown."""
        from beeone_app.delivery import settlement

        return settlement.bank_receipt_movements(self)

    def check_details(self):
        """The tables of the kind are filled and their sum is the amount of the document."""
        from beeone_app.money.doctype.bank_receipt.bank_receipt_form import TABLES

        kind = operation_kinds.base_kind("Bank Receipt", self.get("operation_kind"))
        if kind == "from_delivery_service":
            from beeone_app.delivery import settlement

            settlement.check_breakdown(self)
            return
        if kind == "from_acquirer":
            from beeone_app.company.settings import get_setting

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
        from beeone_app.money.doctype.cash_receipt.cash_receipt import CashReceipt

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

    # ------------------------------------------------------------ GRO-147: the movements

    def base_amount(self, amount) -> float:
        """round(amount × exchange_rate / exchange_multiplicity, 2): the amount in the accounting currency."""
        from beeone_app.money.amounts import base_amount

        return base_amount(amount, self.get("exchange_rate"), self.get("exchange_multiplicity"))

    def cash_movement(self) -> dict:
        """The receipt row of the account of the document (always one, from the header); «from_acquirer»: Σ credited_amount."""
        if self.get("operation_kind") == "from_acquirer":
            amount = sum(float(row.get("credited_amount") or 0) for row in self.get("acquiring_details") or [])
        else:
            amount = float(self.get("document_amount") or 0)
        amount = round(amount, 2)
        return {
            "organization": self.organization,
            "cash_kind": "bank",
            "cash_account_type": "Bank Account",
            "cash_account": self.bank_account,
            "currency": self.currency,
            "amount_currency": amount,
            "amount": self.base_amount(amount),
            "cash_flow_item": self.get("cash_flow_item"),
            "counterparty": self.get("counterparty"),
            "direction": "receipt",
        }

    def settlement_balance(self, register, row, settlement_type, by_documents) -> float:
        """The balance of the type by the contract of the row (by its settlement document under «за документами») in the
        settlement currency, without this document: the balance «before the document»."""
        from frappe.beeone.registers import posting

        conditions = ["organization = %(organization)s", "contract = %(contract)s", "settlement_type = %(type)s"]
        values = {"organization": self.organization, "contract": row.contract, "type": settlement_type}
        if by_documents:
            if not row.get("settlement_document"):
                return 0.0
            conditions.append("settlement_document = %(document)s")
            values["document"] = row.settlement_document
        # T-2823: the balance at the moment of the document — a back-dated payment does not clear a later debt
        moment = posting.document_moment(self)
        conditions.append(
            "(posting_date < %(date)s or (posting_date = %(date)s and coalesce(posting_time, '00:00:00') <= %(time)s))"
        )
        values.update(date=moment.date, time=moment.time)
        if self.get("name"):
            conditions.append("(registrar is null or registrar != %(own)s or registrar_type != 'Bank Receipt')")
            values["own"] = self.name
        found = frappe.db.sql(
            f"select coalesce(sum(amount_currency), 0) from `tab{register}` where {' and '.join(conditions)}", values
        )
        return float(found[0][0]) if found else 0.0

    def settlement_parts(self, register, row, by_documents) -> list[tuple]:
        """А3: [(settlement_type, amount)] of the row. Customer: the debt is cleared up to its balance, the rest is the
        advance. Supplier: the advance is returned up to its balance, the rest is our debt (a receipt). «За
        документами»: the row of the first type is split by the balance of its settlement document (T-2823: an
        overpayment is an advance, not a debt below zero); a row of the other type is not split."""
        from beeone_app.money.amounts import split_debt_advance

        settlement = round(float(row.get("settlement_amount") or 0), 2)
        customer = self.operation_kind == "customer_payment"
        first, second = ("debt", "advance") if customer else ("advance", "debt")
        if by_documents and ((row.get("settlement_type") or "debt") != first or not row.get("settlement_document")):
            return [(row.get("settlement_type") or "debt", settlement)]
        parts = split_debt_advance(settlement, self.settlement_balance(register, row, first, by_documents))
        names = {"debt": first, "advance": second}
        return [(names[kind], round(float(amount), 2)) for kind, amount in parts]

    def settlement_movements(self) -> list[dict]:
        """«Розрахунки з покупцями / постачальниками»: one or two rows per row of the details; the amount in the accounting
        currency is split in proportion, the rounding rest goes to the last part."""
        from beeone_app.money.amounts import share

        kind = operation_kinds.base_kind("Bank Receipt", self.get("operation_kind"))
        if kind == "customer_payment":
            register, order_field = "Customer Settlements", "customer_order"
        elif kind == "supplier_refund":
            register, order_field = "Supplier Settlements", "supplier_order"
        else:
            return []
        customer = kind == "customer_payment"
        result = []
        for row in self.get("payment_details") or []:
            payment = round(float(row.get("payment_amount") or 0), 2)
            settlement = round(float(row.get("settlement_amount") or 0), 2)
            if payment <= 0 or settlement <= 0 or not row.get("contract"):
                continue
            by_documents = frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") == "by_documents"
            total_base = self.base_amount(payment)
            left_base = total_base
            parts = self.settlement_parts(register, row, by_documents)
            for index, (settlement_type, part) in enumerate(parts):
                amount = left_base if index == len(parts) - 1 else share(total_base, part, settlement)
                left_base = round(left_base - amount, 2)
                # customer: the advance is a receipt; supplier: the advance is an expense, the debt a receipt (1С)
                receipt = settlement_type == ("advance" if customer else "debt")
                sign = 1 if receipt else -1
                # the overpayment of a settlement document opens its own position: this document (T-2823)
                overflow = by_documents and settlement_type != (row.get("settlement_type") or "debt")
                if by_documents and not overflow and (settlement_type == "debt" or not customer):
                    document_type, document = row.get("settlement_document_type"), row.get("settlement_document")
                elif overflow or (receipt and customer):
                    document_type, document = "Bank Receipt", self.get("name")
                else:
                    document_type, document = None, None
                result.append(
                    {
                        "organization": self.organization,
                        "counterparty": self.get("counterparty"),
                        "contract": row.contract,
                        "settlement_document_type": document_type,
                        "settlement_document": document,
                        order_field: row.get("order") or None,
                        "settlement_type": settlement_type,
                        "amount_currency": sign * part,
                        "amount": sign * amount,
                        "direction": "receipt" if receipt else "expense",
                    }
                )
        return result

    # ------------------------------------------------------------ GRO-148: calendar, invoices, acquiring, income and expense

    def plan_dates(self, order) -> list:
        """The dates of the plan of the order with a positive rest, the earliest first."""
        from frappe.beeone.registers import query

        rows = query.balance(
            "Payment Calendar",
            at=FAR_DATE,
            filters={"organization": self.organization, "direction": "receipt", "planning_document": order},
            group_by=["payment_date"],
            resources=["amount_currency"],
        )
        return sorted(frappe.utils.getdate(r["payment_date"]) for r in rows if float(r.get("amount_currency") or 0) > 0)

    def calendar_movements(self) -> list[dict]:
        """«Платіжний календар»: an expense per order, the rows of one order are summed; the date is the earliest date of
        the plan with a rest (the document date when there is none)."""
        from beeone_app.company.settings import get_setting

        if self.get("operation_kind") != "customer_payment":
            return []
        from beeone_app.money import calendar

        # T-2779 (А6): the rows without an order close the plans of the invoices and the shipments, FIFO by date
        extra = calendar.settlement_plan_rows(
            self, "receipt", self.get("payment_details"), self.base_amount, ("Sales Invoice for Payment", "Sales Shipment")
        )
        if not get_setting("plan_payment_in_orders"):
            return extra
        orders = {}
        for row in self.get("payment_details") or []:
            if not row.get("order"):
                continue
            group = orders.setdefault((row.get("order_type"), row.order), {"contract": row.get("contract"), "amount": 0.0})
            group["amount"] += float(row.get("payment_amount") or 0)
        result = []
        for (order_type, order), group in orders.items():
            amount = round(group["amount"], 2)
            dates = self.plan_dates(order)
            result.append(
                {
                    "payment_date": dates[0] if dates else self.posting_date,
                    "organization": self.organization,
                    "direction": "receipt",
                    "cash_flow_item": self.get("cash_flow_item"),
                    "counterparty": self.get("counterparty"),
                    "contract": group["contract"],
                    "planning_document_type": order_type,
                    "planning_document": order,
                    "currency": self.currency,
                    "amount_currency": -amount,
                    "amount": -self.base_amount(amount),
                    "movement": "expense",
                }
            )
        return result + extra

    def invoice_movements(self) -> list[dict]:
        """«Рахунки на оплату»: an expense on the settlement amount of each row with an invoice."""
        if self.get("operation_kind") != "customer_payment":
            return []
        result = []
        for row in self.get("payment_details") or []:
            if not row.get("invoice"):
                continue
            invoice_type = row.get("invoice_type") or "Sales Invoice for Payment"
            currency = frappe.db.get_value(invoice_type, row.invoice, "currency") or self.currency
            result.append(
                {
                    "organization": self.organization,
                    "invoice": row.invoice,
                    "counterparty": self.get("counterparty"),
                    "currency": currency,
                    "amount": -round(float(row.get("settlement_amount") or 0), 2),
                    "direction": "expense",
                }
            )
        return result

    def acquiring_movements(self) -> list[dict]:
        """«Розрахунки з еквайрерами»: an expense on the payments of each row (with the commission), no balance control."""
        if self.get("operation_kind") != "from_acquirer":
            return []
        result = []
        for row in self.get("acquiring_details") or []:
            amount = round(float(row.get("payments_amount") or 0), 2)
            operation = row.get("card_operation")
            result.append(
                {
                    "organization": self.organization,
                    "acquiring_terminal": self.get("acquiring_terminal"),
                    "currency": self.currency,
                    "settlement_document_type": "Card Payment" if operation else "Bank Receipt",
                    "settlement_document": operation or self.get("name"),
                    "amount_currency": -amount,
                    "amount": -self.base_amount(amount),
                    "commission_currency": round(float(row.get("commission_amount") or 0), 2),
                    "direction": "expense",
                }
            )
        return result

    def income_expense_movements(self) -> list[dict]:
        """«Доходи і витрати»: «Інше» is an income by the item; «Від еквайрера» is the commission expense by the item of
        the acquiring agreement."""
        kind = operation_kinds.base_kind("Bank Receipt", self.get("operation_kind"))
        if kind == "other":
            return [
                {
                    "organization": self.organization,
                    "business_line": self.get("business_line"),
                    "income_expense_item": self.get("income_expense_item"),
                    "income": self.base_amount(self.get("document_amount")),
                    "direction": "receipt",
                }
            ]
        if kind == "from_acquirer":
            from beeone_app.money.doctype.cash_payment.cash_payment_form import main_business_line

            item = frappe.db.get_value("Acquiring Terminal", self.get("acquiring_terminal"), "commission_expense_item")
            return [
                {
                    "organization": self.organization,
                    "business_line": self.get("business_line") or main_business_line(),
                    "income_expense_item": item,
                    "expense": self.base_amount(self.get("bank_commission")),
                    "direction": "expense",
                }
            ]
        return []

    # ------------------------------------------------------------ GRO-149: cash basis, VAT first event, income and expense book

    def cash_basis_movements(self) -> list[dict]:
        """«Доходи і витрати касовим методом»: «Оплата від покупця» is an income without VAT per row (item «Виручка від
        реалізації»), «Від еквайрера» the commission expense, «Інше» an income by the item; only with the option on."""
        from beeone_app.company.settings import is_enabled

        kind = operation_kinds.base_kind("Bank Receipt", self.get("operation_kind"))
        if kind not in ("customer_payment", "from_acquirer", "other") or not is_enabled("use_cash_basis_reporting"):
            return []
        base = {"organization": self.organization, "payment_document_type": "Bank Receipt", "payment_document": self.get("name")}
        if kind == "other":
            return [
                {
                    **base,
                    "business_line": self.get("business_line"),
                    "income_expense_item": self.get("income_expense_item"),
                    "income": self.base_amount(self.get("document_amount")),
                    "direction": "receipt",
                }
            ]
        if kind == "from_acquirer":
            commission = self.get("bank_commission")
            if not commission or float(commission) <= 0:
                return []
            from beeone_app.money.doctype.cash_payment.cash_payment_form import main_business_line

            item = frappe.db.get_value("Acquiring Terminal", self.get("acquiring_terminal"), "commission_expense_item")
            return [
                {
                    **base,
                    "business_line": self.get("business_line") or main_business_line(),
                    "income_expense_item": item,
                    "expense": self.base_amount(commission),
                    "direction": "expense",
                }
            ]
        item = frappe.db.get_value("Income Expense Item", {"predefined_id": "sales_revenue"})
        rows = []
        for row in self.get("payment_details") or []:
            net = round(float(row.get("payment_amount") or 0) - float(row.get("vat_amount") or 0), 2)
            if net <= 0:
                continue
            rows.append(
                {
                    **base,
                    "business_line": self.get("business_line"),
                    "income_expense_item": item,
                    "settlement_document_type": row.get("settlement_document_type"),
                    "settlement_document": row.get("settlement_document"),
                    "income": self.base_amount(net),
                    "direction": "receipt",
                }
            )
        return rows

    def shipped_by_contract(self, contract) -> float:
        """А1 of the register: what is already shipped under the contract (the first events of the shipment and of the
        service documents, the base with the VAT), in the accounting currency."""
        found = frappe.db.sql(
            """select coalesce(sum(base + vat_amount), 0) from `tabVAT First Event`
            where organization = %(organization)s and contract = %(contract)s and direction = 'issued'
            and event_kind in ('goods_shipment', 'service_document') and movement = 'receipt'""",
            {"organization": self.organization, "contract": contract},
        )
        return float(found[0][0]) if found else 0.0

    def first_event_movements(self) -> list[dict]:
        """«ПДВ: перша подія»: a payment of a customer under a contract with taxable supplies opens the first event
        «Оплата» (receipt, «Видані») by VAT rate and contract; the sum is the payment minus what is already shipped."""
        if self.get("operation_kind") != "customer_payment":
            return []
        from beeone_app.company.policy import is_vat_payer

        if not is_vat_payer(self.organization, self.posting_date):
            return []
        groups: dict = {}
        for row in self.get("payment_details") or []:
            if not row.get("contract") or not row.get("vat_rate"):
                continue
            total = groups.setdefault(row.contract, {})
            part = total.setdefault(row.vat_rate, [0.0, 0.0])
            part[0] += float(row.get("payment_amount") or 0)
            part[1] += float(row.get("vat_amount") or 0)
        rows = []
        for contract, rates in groups.items():
            payment = sum(part[0] for part in rates.values())
            covered = min(self.shipped_by_contract(contract), self.base_amount(payment))
            rest = round(self.base_amount(payment) - covered, 2)
            if rest <= 0:
                continue
            left = rest
            for index, (rate, (amount, vat)) in enumerate(rates.items()):
                share = left if index == len(rates) - 1 else round(rest * amount / payment, 2)
                left = round(left - share, 2)
                # `share` is the part of the payment with VAT; the register keeps the base without VAT (as the shipment does)
                vat_share = round(self.base_amount(vat) * share / self.base_amount(amount), 2) if amount else 0
                rows.append(
                    {
                        "organization": self.organization,
                        "direction": "issued",
                        "counterparty": self.get("counterparty"),
                        "contract": contract,
                        "event_document_type": "Bank Receipt",
                        "event_document": self.get("name"),
                        "vat_rate": rate,
                        "event_kind": "payment",
                        "base": round(share - vat_share, 2),
                        "vat_amount": vat_share,
                        "event_date": self.posting_date,
                        "movement": "receipt",
                    }
                )
        return rows

    def tax_book_movements(self) -> list[dict]:
        """«Книга обліку доходів і витрат»: a sole proprietor (single tax or general system) or a legal entity on the
        single tax of the 3rd group; «Оплата від покупця» is «Дохід»; the refund of a supplier, the loan and the
        contribution of the owner (item of the kind «Інше») are «Не дохід»; the date is the date of the receipt."""
        from beeone_app.retail import tax_adapter

        kind = operation_kinds.base_kind("Bank Receipt", self.get("operation_kind"))
        if kind not in ("customer_payment", "supplier_refund", "loan_received", "other"):
            return []
        if tax_adapter.book_kind(self.organization, self.posting_date) is None:
            return []
        item = None
        vat = 0.0
        amount = float(self.get("document_amount") or 0)
        if kind == "customer_payment":
            entry_kind = "income"
            item = frappe.db.get_value("Income Expense Item", {"predefined_id": "sales_revenue"})
            from beeone_app.money.doctype.cash_payment.cash_payment_form import is_vat_payer

            # a non-payer's income is all the money received (ПКУ п. 292.1); only a payer's income is net of VAT
            if is_vat_payer(self.organization, self.posting_date):
                vat = sum(float(row.get("vat_amount") or 0) for row in self.get("payment_details") or [])
                amount -= vat
        elif kind == "other":
            predefined = frappe.db.get_value("Income Expense Item", self.get("income_expense_item"), "predefined_id")
            if predefined != "owner_contribution":
                return []
            entry_kind = "non_income"
        else:
            entry_kind = "non_income"
        return [
            {
                "organization": self.organization,
                "entry_kind": entry_kind,
                "source_document_type": "Bank Receipt",
                "source_document": self.get("name"),
                "counterparty": self.get("counterparty"),
                "item": item or self.get("income_expense_item"),
                "amount": self.base_amount(amount),
                "vat_amount": self.base_amount(vat),
                "entry_date": self.posting_date,
                "is_manual": 0,
                "direction": "receipt",
            }
        ]

    def management_entries(self, movements: dict) -> list[dict]:
        from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

        chart = _chart()
        kind = operation_kinds.base_kind("Bank Receipt", self.get("operation_kind"))
        bank = (self.bank_account,)
        specs = []

        def spec(code, credit, values, amount, **resources):
            amount = round(float(amount or 0), 2)
            if amount:
                specs.append((code, credit, values, amount, resources))

        if kind in ("customer_payment", "supplier_refund"):
            register = "Customer Settlements" if kind == "customer_payment" else "Supplier Settlements"
            accounts = {"customer_payment": ("30.1", "30.2"), "supplier_refund": ("31.1", "31.2")}[kind]
            for row in movements.get(register) or []:
                credit = accounts[0] if row["settlement_type"] == "debt" else accounts[1]
                pair = (row.get("settlement_document_type"), row.get("settlement_document"))
                contract_currency = frappe.db.get_value("Counterparty Contract", row.get("contract"), "settlement_currency")
                spec(
                    "УП-НР-1" if kind == "customer_payment" else "УП-НР-2",
                    credit,
                    (row.get("counterparty"), row.get("contract"), pair if pair[1] else None),
                    abs(row["amount"]),
                    currency_credit=contract_currency,
                    currency_amount_credit=abs(row.get("amount_currency") or 0),
                )
        elif kind == "other":
            for row in movements.get("Income Expense") or []:
                spec("УП-НР-5", "60", (row.get("income_expense_item"), row.get("business_line")), row.get("income") or row.get("amount"))
        elif kind == "pfu_reimbursement":
            spec("УП-НР-9", "36", (self.get("counterparty"), None), self.base_amount(self.get("document_amount")))

        if not specs:
            return []

        names = {
            "УП-НР-1": "Оплата від покупця",
            "УП-НР-2": "Повернення від постачальника",
            "УП-НР-5": "Інше надходження",
            "УП-НР-9": "Відшкодування від ПФУ",
        }
        total_curr = abs(flt(self.get("document_amount")))
        total_base = sum(item[3] for item in specs)
        rows = []
        for code, credit, values, amount, resources in specs:
            share = round(total_curr * amount / total_base, 2) if total_base else amount
            rows.append(
                _entry(
                    self, chart, "10.2", credit, amount, f"{code} {names.get(code, '')}", bank, values,
                    currency_debit=self.currency, currency_amount_debit=share, **resources,
                )
            )
        return rows

    def make_movements(self):
        # the rows with zero resources are dropped by the platform (FND-006)
        rows = self.settlement_movements()
        kind = operation_kinds.base_kind("Bank Receipt", self.get("operation_kind"))
        result = {
            "Cash Balance": [self.cash_movement()],
            "Customer Settlements": rows if kind == "customer_payment" else [],
            "Supplier Settlements": rows if kind == "supplier_refund" else [],
            "Payment Calendar": self.calendar_movements(),
            "Invoices for Payment Register": self.invoice_movements(),
            "Acquiring Settlements": self.acquiring_movements(),
            "Delivery Settlements": self.delivery_movements(),
            "Income Expense": self.income_expense_movements(),
            "Income Expense Cash Basis": self.cash_basis_movements(),
            "VAT First Event": self.first_event_movements(),
            "Tax Book Entry": self.tax_book_movements(),
        }
        result["Management Entry"] = self.management_entries(result) + settlement_account.management_entries(self, result, receipt=True)
        return result
