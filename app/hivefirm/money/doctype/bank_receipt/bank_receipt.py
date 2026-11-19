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

# GRO-147, GRO-148: the registers the document writes
MOVEMENT_REGISTERS = [
    "Cash Balance",
    "Customer Settlements",
    "Supplier Settlements",
    "Payment Calendar",
    "Invoices for Payment Register",
    "Acquiring Settlements",
    "Income Expense",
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
    from hivefirm.hooks import ensure_document_movements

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

    # ------------------------------------------------------------ GRO-147: the movements

    def base_amount(self, amount) -> float:
        """round(amount × exchange_rate / exchange_multiplicity, 2): the amount in the accounting currency."""
        rate = float(self.get("exchange_rate") or 1)
        multiplicity = int(self.get("exchange_multiplicity") or 1)
        return round(float(amount or 0) * rate / multiplicity, 2)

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
        conditions = ["organization = %(organization)s", "contract = %(contract)s", "settlement_type = %(type)s"]
        values = {"organization": self.organization, "contract": row.contract, "type": settlement_type}
        if by_documents:
            if not row.get("settlement_document"):
                return 0.0
            conditions.append("settlement_document = %(document)s")
            values["document"] = row.settlement_document
        if self.get("name"):
            conditions.append("(registrar is null or registrar != %(own)s or registrar_type != 'Bank Receipt')")
            values["own"] = self.name
        found = frappe.db.sql(
            f"select coalesce(sum(amount_currency), 0) from `tab{register}` where {' and '.join(conditions)}", values
        )
        return float(found[0][0]) if found else 0.0

    def settlement_parts(self, register, row, by_documents) -> list[tuple]:
        """А3: [(settlement_type, amount)] of the row. Customer: the debt is cleared up to its balance, the rest is the
        advance. Supplier: the advance is returned up to its balance, the rest clears the debt (negative). «За
        документами»: the type of the row, no split."""
        from hivefirm.money.amounts import split_debt_advance

        settlement = round(float(row.get("settlement_amount") or 0), 2)
        customer = self.operation_kind == "customer_payment"
        if by_documents:
            return [(row.get("settlement_type") or "debt", settlement)]
        first, second = ("debt", "advance") if customer else ("advance", "debt")
        parts = split_debt_advance(settlement, self.settlement_balance(register, row, first, False))
        names = {"debt": first, "advance": second}
        return [(names[kind], round(float(amount), 2)) for kind, amount in parts]

    def settlement_movements(self) -> list[dict]:
        """«Розрахунки з покупцями / постачальниками»: one or two rows per row of the details; the amount in the accounting
        currency is split in proportion, the rounding rest goes to the last part."""
        kind = self.get("operation_kind")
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
                amount = left_base if index == len(parts) - 1 else round(total_base * part / settlement, 2)
                left_base = round(left_base - amount, 2)
                receipt = customer and settlement_type == "advance"
                sign = 1 if receipt else -1
                if by_documents and (settlement_type == "debt" or not customer):
                    document_type, document = row.get("settlement_document_type"), row.get("settlement_document")
                elif receipt:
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
        from hivefirm.company.settings import get_setting

        if self.get("operation_kind") != "customer_payment" or not get_setting("plan_payment_in_orders"):
            return []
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
                    "amount_currency": amount,
                    "amount": self.base_amount(amount),
                    "movement": "expense",
                }
            )
        return result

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
                    "amount": round(float(row.get("settlement_amount") or 0), 2),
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
                    "amount_currency": amount,
                    "amount": self.base_amount(amount),
                    "commission_currency": round(float(row.get("commission_amount") or 0), 2),
                    "direction": "expense",
                }
            )
        return result

    def income_expense_movements(self) -> list[dict]:
        """«Доходи і витрати»: «Інше» is an income by the item; «Від еквайрера» is the commission expense by the item of
        the acquiring agreement."""
        kind = self.get("operation_kind")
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
            from hivefirm.money.doctype.cash_payment.cash_payment_form import main_business_line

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

    def make_movements(self):
        # the rows with zero resources are dropped by the platform (FND-006); the other registers are GRO-149
        rows = self.settlement_movements()
        kind = self.get("operation_kind")
        return {
            "Cash Balance": [self.cash_movement()],
            "Customer Settlements": rows if kind == "customer_payment" else [],
            "Supplier Settlements": rows if kind == "supplier_refund" else [],
            "Payment Calendar": self.calendar_movements(),
            "Invoices for Payment Register": self.invoice_movements(),
            "Acquiring Settlements": self.acquiring_movements(),
            "Income Expense": self.income_expense_movements(),
        }
