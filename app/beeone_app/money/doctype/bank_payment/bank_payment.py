# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Bank Payment document, «Списання з рахунку» (GRO-013): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-160…GRO-174. The creation on the basis of other documents
and of this one (GRO-171, docs/гроші/списання-з-рахунку.md, «Введення на підставі») is at the end of the module.
"""

import frappe
from frappe import _
from frappe.utils import cint

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.money import settlement_account

DEFAULT_PREFIX = "СР"


MOVEMENT_REGISTERS = ["Cash Balance", "Supplier Settlements", "Customer Settlements", "Payroll Settlements", "Payment Calendar"]
# GRO-168: registers of income and expense, budget, income and expense book, VAT first event
MOVEMENT_REGISTERS += ["Income Expense", "Income Expense Cash Basis", "Budget Settlement", "Tax Book Entry", "VAT First Event"]
# GRO-169: the management and the accounting ledgers (declared here, so that the first posting changes no metadata)
MOVEMENT_REGISTERS += ["Management Entry", "Ledger Entry"]


def ensure_movement_registers():
    """GRO-166/167: declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = list(meta.movement_registers("Bank Payment"))
    wanted = [name for name in MOVEMENT_REGISTERS if frappe.db.exists("Register", name)]
    wanted += [name for name in current if name not in wanted]
    if "Cash Balance" not in wanted or wanted == current:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Bank Payment", wanted)


def on_doctype_update():
    ensure_movement_registers()

def _money(value):
    return f"{float(value):,.2f}".replace(",", " ").replace(".", ",")


class BankPayment(BeeOneDocument):
    @property
    def document_state(self) -> str:
        """GRO-172: «Позначений на видалення» / «Проведений» / «Не проведений» (docs: Статуси)."""
        if cint(self.get("deletion_mark")):
            return _("Позначений на видалення")
        return _("Проведений") if cint(self.get("docstatus")) == 1 else _("Не проведений")

    def check_deletion_mark(self):
        """GRO-172: a posted document is marked for deletion only after the unposting."""
        if cint(self.get("deletion_mark")) and cint(self.get("docstatus")) == 1:
            frappe.throw(_("Проведений документ не можна позначити на видалення без скасування проведення"))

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
        from beeone_app.payroll.writ_payments import validate_bank_payment

        validate_bank_payment(self)
        from beeone_app.money.doctype.bank_payment.bank_payment_form import check_counterparty_fields, check_kind_allowed

        if not self.posting_date:
            frappe.throw("Не заповнено поле „Дата“")
        self.check_deletion_mark()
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
        from beeone_app.money.doctype.bank_payment.bank_payment_form import TABLES

        ensure_movement_registers()
        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")
        self.check_period_open()
        self.check_exchange_receipt_duplicate()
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
        self.check_loan_balance()

    def before_cancel(self):
        # GRO-170: the movements and entries are removed by the unposting; statement_line stays on the document and the
        # cancelled document no longer holds payment_order (the use check ignores docstatus 2), so the order is free again
        self.check_period_open()

    def on_submit(self):
        """GRO-172: the posting of the payment moves its payment order to «Оплачено» (a payment without an order changes nothing)."""
        self._set_order_state("paid")

    def on_cancel(self):
        """GRO-172: the unposting returns the order from «Оплачено» to the state before the payment («Передано в банк»)."""
        self._set_order_state("sent")

    def _set_order_state(self, state):
        order = self.get("payment_order")
        if not order:
            return
        from beeone_app.money.doctype.payment_order.payment_order import set_state_system

        current = frappe.db.get_value("Payment Order", order, "order_state")
        if state == "paid":
            if current == "paid":
                return
            if current == "prepared":
                set_state_system(order, "sent")
            set_state_system(order, "paid")
        elif current == "paid" and not frappe.db.exists(
            "Bank Payment", {"payment_order": order, "name": ("!=", self.name), "docstatus": 1}
        ):
            set_state_system(order, "sent")

    def before_update_after_submit(self):
        """GRO-170, editing in place (П17): the base class reposts the document in the same transaction (the movements
        are replaced); here the period of the old and the new date and the balance of the account are checked again.
        A failed check rejects the save, so the old movements stay."""
        from beeone_app.money.doctype.bank_payment.bank_payment_form import TABLES

        ensure_movement_registers()
        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")
        old = self.get_doc_before_save()
        if old is not None and old.get("posting_date") != self.get("posting_date"):
            self.check_period_open_for(old)
        self.check_period_open()
        for table, kinds in TABLES.items():
            if self.get("operation_kind") in kinds:
                field = "amount" if table == "taxes" else "payment_amount"
                total = round(sum(float(row.get(field) or 0) for row in self.get(table) or []), 2)
                if total != round(float(self.get("document_amount") or 0), 2):
                    frappe.throw("Сума документа не дорівнює сумі розшифровки")
        self.check_account_balance()
        self.check_loan_balance()

    def check_loan_balance(self):
        """GRO-336: the body of the repayment does not exceed the principal balance of the loan on the document date.
        The stored rows of this document are left out, so a repost or an edit in place counts the new amounts only."""
        loan = self.get("loan")
        if self.get("operation_kind") != "loan_repayment" or not loan:
            return
        from frappe.utils import getdate

        date = getdate(self.get("posting_date"))
        name = self.name or ""
        drawn = frappe.db.sql(
            """select coalesce(sum(document_amount), 0) from `tabBank Receipt`
            where docstatus = 1 and operation_kind = 'loan_received' and loan = %s and posting_date <= %s""",
            (loan, date))[0][0]
        paid, interest = frappe.db.sql(
            """select coalesce(sum(document_amount), 0), coalesce(sum(interest_amount), 0) from `tabBank Payment`
            where docstatus = 1 and operation_kind = 'loan_repayment' and loan = %s and posting_date <= %s and name != %s""",
            (loan, date, name))[0]
        balance = round(float(drawn) - (float(paid) - float(interest)), 2)
        body = round(float(self.get("document_amount") or 0) - float(self.get("interest_amount") or 0), 2)
        if body > balance:
            frappe.throw(f"Сума погашення тіла {_money(body)} перевищує залишок кредиту {_money(balance)} на дату документа")

    def check_period_open_for(self, doc):
        from frappe.beeone.registers import posting

        if posting.period_locked(doc):
            frappe.throw("Дата документа в закритому періоді")

    def check_account_balance(self):
        """The balance of the account at the moment of the document (earlier posted documents) covers the amount.

        Same control as `beeone_app.money.balances` (register Cash Balance, GRO-004): the role «Керівник» holds the right
        «Проводити з від'ємними залишками грошей» and posts with a negative balance.
        """
        from frappe.beeone.registers import posting

        from beeone_app.money.balances import allow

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
        from beeone_app.company.settings import get_setting
        from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

        if not get_setting("accounting_currency") or not self.currency:
            return
        if not get_rate(self.currency, self.posting_date):
            frappe.throw(f"Не задано курс валюти {self.currency} на {str(self.posting_date)[:10]}")

    @frappe.whitelist()
    def fill_by_requests(self):
        """Command «Заповнити за заявками» (GRO-171)."""
        from beeone_app.money.doctype.bank_payment.bank_payment_form import fill_by_requests

        fill_by_requests(self)
        return self

    def check_exchange_receipt_duplicate(self):
        """T-3025: the exchange posts both legs itself; a posted «Продаж валюти» receipt of the same deal would double it."""
        if self.get("operation_kind") != "currency_exchange":
            return
        found = duplicate_exchange_receipt(self)
        if found:
            frappe.throw(f"Купівлю / продаж валюти вже проведено надходженням {found}: списання продублює проводки і рух грошей")

    def before_insert(self):
        # a number is unique: an existing one is never taken over (the next number is given by the numbering)
        if self.name and frappe.db.exists(self.doctype, self.name):
            frappe.throw(f"Документ з номером {self.name} уже існує")
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    # ------------------------------------------------------------ GRO-166: movements of «Грошові кошти»

    def _base_amount(self, amount) -> float:
        """The amount in the accounting currency at the rate of the document."""
        from beeone_app.money.amounts import base_amount

        return base_amount(amount, self.get("exchange_rate"), self.get("exchange_multiplicity"))

    def cash_movement(self) -> dict:
        """The expense row of the account of the document (always one, from the header)."""
        amount = round(float(self.get("document_amount") or 0), 2)
        return {
            "organization": self.organization,
            "cash_kind": "bank",
            "cash_account_type": "Bank Account",
            "cash_account": self.bank_account,
            "currency": self.currency,
            "amount_currency": -amount,
            "amount": -self._base_amount(amount),
            "cash_flow_item": self.get("cash_flow_item"),
            "counterparty": self.get("counterparty"),
            "direction": "expense",
        }

    def exchange_movement(self) -> dict | None:
        """А6: the receipt on `currency_account` of document_amount × rate / multiplicity / rate of that account's currency."""
        from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

        if self.get("operation_kind") != "currency_exchange" or not self.get("currency_account"):
            return None
        currency = frappe.db.get_value("Bank Account", self.currency_account, "currency")
        found = get_rate(currency, self.posting_date)
        if not found:
            frappe.throw(f"Не задано курс валюти {currency} на {str(self.posting_date)[:10]}")
        received = round(float(self.get("received_amount") or 0), 2)
        if received:
            # T-3025: the amount actually credited (bought currency) at the rate of the deal; the value is at the NBU rate
            # (П(С)БО 21 п. 8), the difference to the paid amount is 942 / 711 (СР-6в)
            amount = received
            accounting = round(amount * found[0] / (found[1] or 1), 2)
        else:
            accounting = self._base_amount(self.get("document_amount"))
            base = float(self.get("document_amount") or 0) * float(self.get("exchange_rate") or 1) / int(self.get("exchange_multiplicity") or 1)
            amount = round(base / (found[0] / (found[1] or 1)), 2)
        return {
            "organization": self.organization,
            "cash_kind": "bank",
            "cash_account_type": "Bank Account",
            "cash_account": self.currency_account,
            "currency": currency,
            "amount_currency": amount,
            "amount": accounting,
            "cash_flow_item": self.get("cash_flow_item"),
            "counterparty": self.get("counterparty"),
            "direction": "receipt",
        }

    # ------------------------------------------------------------ GRO-167: settlements, personnel, payment calendar

    def calendar_movements(self) -> list[dict]:
        """«Платіжний календар»: a payment to a supplier clears the plan of the request, else the invoice, else the order."""
        if self.get("operation_kind") != "supplier_payment":
            return []
        rows = []
        for row in self.get("payment_details") or []:
            if row.get("payment_request"):
                planning = ("Payment Request", row.payment_request)
            elif row.get("invoice"):
                planning = (row.get("invoice_type"), row.invoice)
            elif row.get("order"):
                planning = (row.get("order_type"), row.order)
            else:
                # T-2779 (А6): a row with a receipt only closes the plan of the receipt, FIFO by date
                from beeone_app.money import calendar

                rows.extend(calendar.settlement_plan_rows(self, "payment", [row], self._base_amount, ("Purchase Receipt",)))
                continue
            amount = round(float(row.get("payment_amount") or 0), 2)
            rows.append(
                {
                    "payment_date": self.posting_date,
                    "organization": self.organization,
                    "direction": "payment",
                    "cash_flow_item": self.get("cash_flow_item"),
                    "counterparty": self.get("counterparty"),
                    "contract": row.get("contract"),
                    "planning_document_type": planning[0],
                    "planning_document": planning[1],
                    "currency": self.currency,
                    "amount_currency": -amount,
                    "amount": -self._base_amount(amount),
                    "movement": "expense",
                }
            )
        return rows

    def payroll_movements(self) -> list[dict]:
        from beeone_app.payroll.deposits import is_deposit_payment
        from beeone_app.payroll.statement_payments import distribute

        if self.get('operation_kind') != 'payroll' or not self.get('payroll_sheet') or is_deposit_payment(self):
            return []
        period = frappe.db.get_value('Payroll Statement', self.payroll_sheet, 'pay_period')
        return [dict(organization=self.organization, employee=r['employee'], pay_period=period,
            amount=-self._base_amount(r['amount']), direction='expense')
            for r in distribute(self.payroll_sheet, self.document_amount, exclude=(self.doctype, self.name),
                                employee=self.get('payroll_employee'))]

    def _settlement_balance(self, register, row, settlement_type, by_documents) -> float:
        """Balance of the type by the contract of the row (of the settlement document under «за документами»),
        without this document: the balance «before the document»."""
        from frappe.beeone.registers import posting

        conditions = ["organization = %(organization)s", "contract = %(contract)s", "settlement_type = %(type)s"]
        values = {"organization": self.organization, "contract": row.contract, "type": settlement_type}
        if by_documents and settlement_type == "debt":
            if not row.get("settlement_document"):
                return 0.0  # an advance row of the mode «за документами» clears no debt
            conditions.append("settlement_document_type = %(kind)s and settlement_document = %(document)s")
            values.update(kind=row.get("settlement_document_type"), document=row.settlement_document)
        # T-2823: the balance at the moment of the document — a back-dated payment does not clear a later debt
        moment = posting.document_moment(self)
        conditions.append(
            "(posting_date < %(date)s or (posting_date = %(date)s and coalesce(posting_time, '00:00:00') <= %(time)s))"
        )
        values.update(date=moment.date, time=moment.time)
        if self.get("name"):
            conditions.append("(registrar is null or registrar != %(own)s or registrar_type != 'Bank Payment')")
            values["own"] = self.name
        found = frappe.db.sql(f"select coalesce(sum(amount_currency), 0) from `tab{register}` where {' and '.join(conditions)}", values)
        return float(found[0][0]) if found else 0.0

    def _settlement_row(self, row, order_field, direction, settlement_type, share, settlement_amount, by_documents) -> dict:
        """One row of the register: an expense is negative, a receipt positive; `share` is the part of the row amount."""
        if by_documents and settlement_type == "debt":
            document_type, document = row.get("settlement_document_type"), row.get("settlement_document")
        elif by_documents:
            document_type, document = "Bank Payment", self.name
        else:
            document_type, document = None, None
        sign = 1 if direction == "receipt" else -1
        return {
            "organization": self.organization,
            "counterparty": self.get("counterparty"),
            "contract": row.get("contract"),
            "settlement_document_type": document_type,
            "settlement_document": document,
            order_field: row.get("order") or None,
            "settlement_type": settlement_type,
            "amount_currency": sign * round(settlement_amount, 2),
            "amount": sign * self._base_amount(share),
            "direction": direction,
        }

    def _split_rows(self, register, order_field, close_type, open_type) -> list[dict]:
        """А3: `close_type` is cleared up to its balance before the document, the rest opens `open_type` (the
        rounding rest goes to the opening part); the settlement amount is split in proportion (А2)."""
        from beeone_app.money.amounts import share

        rows = []
        for row in self.get("payment_details") or []:
            payment = round(float(row.get("payment_amount") or 0), 2)
            settlement = round(float(row.get("settlement_amount") or 0), 2)
            if payment <= 0 or settlement <= 0 or not row.get("contract"):
                continue
            by_documents = frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") == "by_documents"
            take = round(min(settlement, max(self._settlement_balance(register, row, close_type, by_documents), 0)), 2)
            closed_payment = share(payment, take, settlement) if take else 0
            if take > 0:
                rows.append(self._settlement_row(row, order_field, "expense", close_type, closed_payment, take, by_documents))
            if round(settlement - take, 2) > 0:
                rows.append(
                    self._settlement_row(row, order_field, "receipt", open_type, round(payment - closed_payment, 2), settlement - take, by_documents)
                )
        return rows

    def supplier_settlement_movements(self) -> list[dict]:
        """«Розрахунки з постачальниками»: expense «Борг» up to the debt, the rest is the receipt «Аванс»."""
        if self.get("operation_kind") != "supplier_payment":
            return []
        return self._split_rows("Supplier Settlements", "supplier_order", "debt", "advance")

    def customer_settlement_movements(self) -> list[dict]:
        """«Розрахунки з покупцями»: expense «Аванс» up to the customer advance, the rest is the receipt «Борг»."""
        if self.get("operation_kind") != "customer_refund":
            return []
        return self._split_rows("Customer Settlements", "customer_order", "advance", "debt")

    # ------------------------------------------------------------ GRO-168: income and expense, budget, book, VAT first event

    def _interest(self) -> float:
        return round(float(self.get("interest_amount") or 0), 2) if self.get("operation_kind") == "loan_repayment" else 0.0

    def income_expense_movements(self) -> list[dict]:
        """«Доходи і витрати»: «Інше» is an expense of the whole amount, a loan repayment only of the interest (not the body)."""
        kind = self.get("operation_kind")
        if kind == "other":
            amount = self.get("document_amount")
        elif kind == "loan_repayment" and self._interest() > 0 and not self.get("loan"):
            # T-2284: with `loan` the interest expense was recognized by the accrual, the payment only lowers the liability
            amount = self._interest()
        else:
            return []
        return [
            {
                "organization": self.organization,
                "business_line": self.get("business_line"),
                "income_expense_item": self.get("income_expense_item"),
                "expense": self._base_amount(amount),
                "direction": "expense",
            }
        ]

    def _settlement_item(self, row) -> dict | None:
        """The item and the business line the settlement document wrote into «Доходи і витрати» (None for an advance)."""
        if not row.get("settlement_document"):
            return None
        found = frappe.get_all(
            "Income Expense",
            filters={"registrar": row.settlement_document, "direction": "expense"},
            fields=["income_expense_item", "business_line"],
            order_by="line_no asc",
            limit=1,
        )
        return found[0] if found else None

    def cash_basis_movements(self) -> list[dict]:
        """«Доходи і витрати касовим методом»: an expense without VAT, only when the option is on."""
        from beeone_app.company.settings import is_enabled

        kind = self.get("operation_kind")
        if kind not in ("supplier_payment", "other", "loan_repayment") or not is_enabled("use_cash_basis_reporting"):
            return []
        base = {"organization": self.organization, "direction": "expense", "payment_document_type": "Bank Payment", "payment_document": self.name}
        if kind in ("other", "loan_repayment"):
            amount = self.get("document_amount") if kind == "other" else self._interest()
            if not amount or float(amount) <= 0:
                return []
            return [
                {
                    **base,
                    "business_line": self.get("business_line"),
                    "income_expense_item": self.get("income_expense_item"),
                    "expense": self._base_amount(amount),
                }
            ]
        rows = []
        for row in self.get("payment_details") or []:
            item = self._settlement_item(row)
            if not item:
                continue
            net = float(row.get("payment_amount") or 0) - float(row.get("vat_amount") or 0)
            rows.append(
                {
                    **base,
                    "business_line": item.business_line,
                    "income_expense_item": item.income_expense_item,
                    "settlement_document_type": row.get("settlement_document_type"),
                    "settlement_document": row.get("settlement_document"),
                    "expense": self._base_amount(net),
                }
            )
        return rows

    def budget_movements(self) -> list[dict]:
        """«Розрахунки з бюджетом»: every row of «Податки» is a receipt `paid`; only an organization without accounting
        (T-923: with accounting only the entries are written)."""
        if self.get("operation_kind") != "tax_payment":
            return []
        from beeone_app.ledger.policy import ledger_enabled_on

        if ledger_enabled_on(self.organization, self.posting_date):
            return []
        return [
            {
                "organization": self.organization,
                "charge_kind": row.get("charge_kind"),
                "tax_period": row.get("tax_period"),
                "source_document_type": "Bank Payment",
                "source_document": self.name,
                "accrued": 0,
                "paid": self._base_amount(row.get("amount")),
                "direction": "receipt",
            }
            for row in self.get("taxes") or []
        ]

    def tax_book_movements(self) -> list[dict]:
        """«Книга обліку доходів і витрат»: own SSC of a sole proprietor on the general system is an expense on the
        payment date; other taxes are not an expense (no record)."""
        if self.get("operation_kind") != "tax_payment":
            return []
        from beeone_app.retail import tax_adapter

        if tax_adapter.book_kind(self.organization, self.posting_date) != "fop_general":
            return []
        item = frappe.db.get_value("Income Expense Item", {"predefined_id": "social_contributions"})
        return [
            {
                "organization": self.organization,
                "entry_kind": "expense",
                "source_document_type": "Bank Payment",
                "source_document": self.name,
                "counterparty": self.get("counterparty"),
                "item": item,
                "amount": self._base_amount(row.get("amount")),
                "vat_amount": 0,
                "entry_date": self.posting_date,
                "is_manual": 0,
                "direction": "receipt",
            }
            for row in self.get("taxes") or []
            if row.get("charge_kind") == "ssc_self"
        ]

    def first_event_movements(self) -> list[dict]:
        """«ПДВ: перша подія»: a payment to a supplier opens the first event «received» (receipt), by VAT rate and contract."""
        if self.get("operation_kind") != "supplier_payment":
            return []
        from beeone_app.company.policy import is_vat_payer

        if not is_vat_payer(self.organization, self.posting_date):
            return []
        if not frappe.db.get_value("Counterparty", self.get("counterparty"), "itn"):
            return []
        groups: dict = {}
        for row in self.get("payment_details") or []:
            total = groups.setdefault((row.get("vat_rate"), row.get("contract")), [0.0, 0.0])
            total[0] += float(row.get("payment_amount") or 0)
            total[1] += float(row.get("vat_amount") or 0)
        rows = []
        for (rate, contract), (payment, vat) in groups.items():
            if not round(vat, 2):
                continue
            rows.append(
                {
                    "organization": self.organization,
                    "direction": "received",
                    "counterparty": self.get("counterparty"),
                    "contract": contract,
                    "event_document_type": "Bank Payment",
                    "event_document": self.name,
                    "vat_rate": rate,
                    "event_kind": "payment",
                    "base": self._base_amount(payment),
                    "vat_amount": self._base_amount(vat),
                    "event_date": self.posting_date,
                    "movement": "receipt",
                }
            )
        return rows

    # ------------------------------------------------------------ GRO-169: management ledger (УП-СР-1…9)

    def _bank_credit(self, entry_amounts: list[float]) -> list[float]:
        """Currency amounts of the bank account credit for entries of the given base amounts: the payment amount
        is spread in proportion (the last entry takes the rounding rest)."""
        total_base = sum(entry_amounts)
        total_currency = round(float(self.get("document_amount") or 0), 2)
        shares, rest = [], total_currency
        for index, amount in enumerate(entry_amounts):
            if index == len(entry_amounts) - 1 or not total_base:
                share = rest
            else:
                share = round(total_currency * amount / total_base, 2)
            rest = round(rest - share, 2)
            shares.append(share)
        return shares

    def management_entries(self, movements: dict) -> list[dict]:
        """УП-СР-1…УП-СР-9: the amounts are taken from the movements of this document (not calculated again); the
        subconto are the fields of the document. A normalization error cancels the posting."""
        from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _chart, _entry

        chart = _chart()
        kind = self.get("operation_kind")
        bank = (self.bank_account,)
        specs = []  # (code, debit, debit values, base amount, currency kwargs of the debit side)

        def spec(code, debit, values, amount, **resources):
            amount = round(float(amount or 0), 2)
            if amount:
                specs.append((code, debit, values, amount, resources))

        if kind in ("supplier_payment", "customer_refund"):
            register = "Supplier Settlements" if kind == "supplier_payment" else "Customer Settlements"
            accounts = {"supplier_payment": ("31.1", "31.2"), "customer_refund": ("30.1", "30.2")}[kind]
            for row in movements.get(register) or []:
                debit = accounts[0] if row["settlement_type"] == "debt" else accounts[1]
                pair = (row.get("settlement_document_type"), row.get("settlement_document"))
                contract_currency = frappe.db.get_value("Counterparty Contract", row.get("contract"), "settlement_currency")
                spec(
                    "УП-СР-1" if kind == "supplier_payment" else "УП-СР-2",
                    debit,
                    (row.get("counterparty"), row.get("contract"), pair if pair[1] else None),
                    abs(row["amount"]),
                    currency_debit=contract_currency,
                    currency_amount_debit=abs(row.get("amount_currency") or 0),
                )
        elif kind == "tax_payment":
            for row in self.get("taxes") or []:
                spec("УП-СР-3", "34", (row.tax,), self._base_amount(row.amount))
        elif kind == "payroll":
            for row in movements.get("Payroll Settlements") or []:
                spec("УП-СР-4", "33", (row["employee"],), abs(row["amount"]))
        elif kind == "cash_withdrawal":
            spec("УП-СР-5", "10.1", (("Cash Box", self.cash_box),), self._base_amount(self.get("document_amount")))
        elif kind == "currency_exchange":
            for row in movements.get("Cash Balance") or []:
                if row["direction"] == "receipt":
                    spec(
                        "УП-СР-6",
                        "10.2",
                        (row["cash_account"],),
                        row["amount"],
                        currency_debit=row["currency"],
                        currency_amount_debit=row["amount_currency"],
                    )
        elif kind == "loan_repayment":
            interest = self._interest()
            # T-2284: with `loan` the interest is not an expense, Дт 36 takes the whole amount (body and interest)
            body = round(float(self.get("document_amount") or 0) - (0 if self.get("loan") else interest), 2)
            spec("УП-СР-7", "36", (self.get("counterparty"), self.get("loan_contract")), self._base_amount(body))
            for row in movements.get("Income Expense") or []:
                spec("УП-СР-8", "70", (row.get("income_expense_item"), row.get("business_line")), row["expense"])
        elif kind == "other":
            for row in movements.get("Income Expense") or []:
                spec("УП-СР-9", "70", (row.get("income_expense_item"), row.get("business_line")), row["expense"])

        if kind == "loan_repayment":
            # the credit currency amount of every part is its own part of the payment
            interest = 0 if self.get("loan") else self._interest()
            currency_amounts = [round(float(self.get("document_amount") or 0) - interest, 2), interest]
            parts = {"УП-СР-7": currency_amounts[0], "УП-СР-8": currency_amounts[1]}
            shares = [parts[item[0]] for item in specs]
        else:
            shares = self._bank_credit([item[3] for item in specs])
        names = {
            "УП-СР-1": "Оплата постачальнику", "УП-СР-2": "Повернення покупцю", "УП-СР-3": "Сплата податків",
            "УП-СР-4": "Виплата зарплати", "УП-СР-5": "Зняття готівки", "УП-СР-6": "Купівля або продаж валюти",
            "УП-СР-7": "Погашення кредиту", "УП-СР-8": "Відсотки за кредитом", "УП-СР-9": "Комісія банку, інше",
        }
        rows = []
        for (code, debit, values, amount, resources), share in zip(specs, shares):
            rows.append(
                _entry(
                    self, chart, debit, "10.2", amount, f"{code} {names[code]}", values, bank,
                    currency_credit=self.currency, currency_amount_credit=share, **resources,
                )
            )
        return rows

    def make_movements(self):
        rows = [self.cash_movement(), self.exchange_movement()]
        result = {
            "Cash Balance": [row for row in rows if row and round(float(row["amount_currency"]), 2)],
            "Supplier Settlements": self.supplier_settlement_movements(),
            "Customer Settlements": self.customer_settlement_movements(),
            "Payroll Settlements": self.payroll_movements(),
            "Payment Calendar": self.calendar_movements(),
            "Income Expense": self.income_expense_movements(),
            "Income Expense Cash Basis": self.cash_basis_movements(),
            "Budget Settlement": self.budget_movements(),
            "Tax Book Entry": self.tax_book_movements(),
            "VAT First Event": self.first_event_movements(),
        }
        result["Management Entry"] = self.management_entries(result) + settlement_account.management_entries(self, result, receipt=False)
        return result


# ---------------------------------------------------------------- GRO-171: creation on the basis

MESSAGE_NOT_POSTED = "Документ-підставу не проведено"
MESSAGE_NOTHING_TO_PAY = "Немає залишку до оплати"
RECEIPT_KINDS = {"supplier_payment": "supplier_refund", "currency_exchange": "currency_sale", "cash_withdrawal": "collection"}
# Payment Order Detail.basis_document_type -> the reference columns of a row of Bank Payment Detail
ORDER_BASIS_COLUMNS = {
    "Supplier Invoice for Payment": ("invoice_type", "invoice"),
    "Supplier Order": ("order_type", "order"),
    "Purchase Receipt": ("settlement_document_type", "settlement_document"),
}


def basis_entries():
    """Rows of the platform `BASIS`: five sources → Bank Payment, Bank Payment → Bank Receipt."""
    module = "beeone_app.money.doctype.bank_payment.bank_payment"
    args = {"source_name": "{name}"}
    sources = (
        ("Payment Order", "make_from_payment_order", None),
        ("Supplier Invoice for Payment", "make_from_supplier_invoice", 1),
        ("Supplier Order", "make_from_supplier_order", 1),
        ("Purchase Receipt", "make_from_purchase_receipt", 1),
        ("Payment Request", "make_from_payment_request", None),
        ("Customer Return", "make_from_customer_return", 1),
    )
    entries = []
    for source, method, submitted in sources:
        entry = {"source": source, "target": "Bank Payment", "label": "Списання з рахунку", "method": f"{module}.{method}", "args": args}
        if submitted:
            entry["submitted"] = 1
        entries.append(entry)
    entries.append(
        {
            "source": "Bank Payment",
            "target": "Bank Receipt",
            "label": "Надходження на рахунок",
            "method": f"{module}.make_bank_receipt",
            "args": args,
            "submitted": 1,
            "when": {"operation_kind": list(RECEIPT_KINDS)},
        }
    )
    return entries


def _d(value):
    from decimal import Decimal

    return Decimal(str(value or 0))


def _posted(doctype, name):
    doc = frappe.get_doc(doctype, name)
    if doc.docstatus != 1:
        frappe.throw(MESSAGE_NOT_POSTED)
    return doc


def _account_for(organization, currency):
    """The main account of the organization when it has the currency, else the only open account in the currency."""
    from beeone_app.money.doctype.bank_payment.bank_payment_form import main_bank_account

    main = main_bank_account(organization)
    if not currency or (main and frappe.db.get_value("Bank Account", main, "currency") == currency):
        return main
    found = frappe.get_all(
        "Bank Account",
        filters={"owner": organization, "is_closed": 0, "deletion_mark": 0, "currency": currency},
        pluck="name",
        limit=2,
    )
    return found[0] if len(found) == 1 else main


def _new_payment(kind, organization, currency, date=None):
    """A draft Bank Payment with the header of the creation defaults (account, currency, rate, cash flow item)."""
    from beeone_app.money.doctype.bank_payment.bank_payment_form import default_cash_flow_item
    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

    today = frappe.utils.nowdate()
    doc = frappe.new_doc("Bank Payment")
    doc.operation_kind = kind
    doc.organization = organization
    doc.posting_date = date or today
    doc.posting_time = frappe.utils.nowtime()
    doc.bank_account = _account_for(organization, currency)
    doc.currency = (frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.bank_account else None) or currency
    found = get_rate(doc.currency, str(doc.posting_date)[:10])
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found
    doc.cash_flow_item = default_cash_flow_item(kind)
    return doc


def _finish(doc, amount):
    """Fill the amount and the purpose of the new document; a zero remainder is shown, the save then refuses it."""
    from beeone_app.money.doctype.bank_payment.bank_payment_form import _fill_counterparty_account, _fill_purpose, calculate_totals
    from beeone_app.money.doctype.cash_payment import cash_payment_form as cash

    if amount <= 0:
        frappe.msgprint(MESSAGE_NOTHING_TO_PAY, alert=True)
    doc.document_amount = float(amount)
    # А2, А5: the settlement amount, rate, multiplicity and the VAT of the rows (GRO-11-2)
    for row in doc.get("payment_details") or []:
        cash._fill_vat_rate(doc, row)
    cash._recalculate_rows(doc)
    calculate_totals(doc)
    if doc.get("counterparty"):
        contract = doc.payment_details[0].contract if doc.get("payment_details") else None
        _fill_counterparty_account(doc, contract)
    _fill_purpose(doc)
    return doc


def _supplier_payment(basis, amount, row, purpose=None):
    """The shared part of the creation of a payment to the supplier by a purchase document."""
    doc = _new_payment("supplier_payment", basis.organization, basis.currency)
    doc.counterparty = basis.counterparty
    amount = round(float(amount), 2)
    row = {"contract": basis.contract, "payment_amount": max(amount, 0.0), **row}
    doc.append("payment_details", row)
    if purpose:
        doc.payment_purpose = purpose[:250]
    return _finish(doc, max(amount, 0.0))


@frappe.whitelist()
def make_from_payment_order(source_name):
    """All the requisites of the order; the date is the date of the order unless it is in the past."""
    from beeone_app.money.doctype.bank_payment.bank_payment_form import _fill_from_payment_order

    order = frappe.get_doc("Payment Order", source_name)
    today = frappe.utils.nowdate()
    date = str(order.posting_date)[:10] if order.posting_date and str(order.posting_date)[:10] >= today else today
    doc = _new_payment(order.operation_kind, order.organization, order.currency, date)
    if order.get("writ_of_execution"):
        doc.operation_kind = "other_settlements"
        doc.ledger_account = "6853"
    if order.bank_account:
        doc.bank_account = order.bank_account
        doc.currency = frappe.db.get_value("Bank Account", order.bank_account, "currency") or order.currency
    for field in ("counterparty", "counterparty_bank_account", "payroll_sheet", "loan_contract", "payment_purpose"):
        if order.get(field):
            doc.set(field, order.get(field))
    if order.cash_flow_item:
        doc.cash_flow_item = order.cash_flow_item
    doc.payment_order = order.name
    _fill_from_payment_order(doc)
    for source in order.get("payment_details") or []:
        row = {"contract": source.contract, "payment_amount": source.payment_amount, "vat_rate": source.vat_rate, "vat_amount": source.vat_amount}
        columns = ORDER_BASIS_COLUMNS.get(source.get("basis_document_type"))
        if columns and source.get("basis_document"):
            row[columns[0]], row[columns[1]] = source.basis_document_type, source.basis_document
            if columns[0] == "settlement_document_type":
                row["settlement_type"] = "debt"
        doc.append("payment_details", row)
    for source in order.get("taxes") or []:
        doc.append("taxes", {key: source.get(key) for key in ("tax", "charge_kind", "tax_period", "amount")})
    doc.document_amount = order.document_amount
    from beeone_app.money.doctype.bank_payment.bank_payment_form import calculate_totals

    calculate_totals(doc)
    return doc


@frappe.whitelist()
def make_from_supplier_invoice(source_name):
    from beeone_app.money.doctype.payment_request.payment_request_basis import INVOICE, _invoice_remainder

    invoice = _posted(INVOICE, source_name)
    return _supplier_payment(invoice, _invoice_remainder(invoice), {"invoice_type": INVOICE, "invoice": invoice.name})


@frappe.whitelist()
def make_from_supplier_order(source_name):
    from beeone_app.money.doctype.payment_request.payment_request_basis import ORDER, _order_rows

    order = _posted(ORDER, source_name)
    remainder = sum((_d(row["amount_currency"]) for row in _order_rows(order)), _d(0))
    return _supplier_payment(order, float(remainder), {"order_type": ORDER, "order": order.name})


@frappe.whitelist()
def make_from_purchase_receipt(source_name):
    from beeone_app.money.doctype.payment_request.payment_request_basis import RECEIPT, _receipt_debt

    receipt = _posted(RECEIPT, source_name)
    return _supplier_payment(
        receipt,
        _receipt_debt(receipt),
        {"settlement_document_type": RECEIPT, "settlement_document": receipt.name, "settlement_type": "debt"},
    )


@frappe.whitelist()
def make_from_payment_request(source_name):
    """The remainder of the request (amount minus paid) with the counterparty and the contract of the request."""
    from beeone_app.money.doctype.bank_payment.bank_payment_form import payment_request_balance

    request = frappe.get_doc("Payment Request", source_name)
    doc = _supplier_payment(
        request,
        payment_request_balance(request.name),
        {"payment_request": request.name},
        request.get("payment_purpose"),
    )
    if request.get("bank_account") and request.get("cash_kind") == "bank":
        doc.bank_account = request.bank_account
    return doc


@frappe.whitelist()
def make_from_customer_return(source_name):
    """Kind «Повернення покупцю»: the counterparty, the contract and the amount of the return."""
    ret = _posted("Customer Return", source_name)
    doc = _new_payment("customer_refund", ret.organization, ret.currency)
    doc.counterparty = ret.counterparty
    amount = round(float(ret.document_amount or 0), 2)
    doc.append("payment_details", {"contract": ret.contract, "payment_amount": amount})
    return _finish(doc, amount)


def duplicate_exchange_receipt(payment) -> str | None:
    """The posted «Продаж валюти» Bank Receipt of the same deal as the exchange `payment` (the account credited by the
    payment, the date and the credited amount), if any (T-3025)."""
    movement = payment.exchange_movement()
    if not movement:
        return None
    found = frappe.get_all(
        "Bank Receipt",
        filters={
            "docstatus": 1,
            "operation_kind": "currency_sale",
            "organization": payment.organization,
            "posting_date": payment.posting_date,
            "bank_account": payment.get("currency_account"),
        },
        fields=["name", "document_amount"],
    )
    amount = float(movement["amount_currency"])
    return next((row.name for row in found if abs(float(row.document_amount or 0) - amount) < 0.005), None)


@frappe.whitelist()
def make_bank_receipt(source_name):
    """Bank Receipt on a posted payment: supplier refund, sale of the currency (А6 amount) or collection."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

    source = _posted("Bank Payment", source_name)
    kind = RECEIPT_KINDS.get(source.operation_kind)
    if not kind:
        frappe.throw(f"Введення на підставі недоступне для виду {source.operation_kind}")
    if kind == "currency_sale":
        # T-3025: the payment of the kind already posts both legs (СР-6, СР-6б, СР-6в) and the receipt of the register
        frappe.throw(
            f"Купівля / продаж валюти за документом {source.name} уже проведено повністю (списання і зарахування): "
            "надходження на підставі створювати не потрібно"
        )
    today = frappe.utils.nowdate()
    doc = frappe.new_doc("Bank Receipt")
    doc.operation_kind = kind
    doc.organization = source.organization
    doc.posting_date = today
    doc.posting_time = frappe.utils.nowtime()
    doc.bank_account, doc.currency = source.bank_account, source.currency
    amount = round(float(source.document_amount or 0), 2)
    found = get_rate(doc.currency, today)
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found
    if kind == "supplier_refund":
        doc.counterparty = source.counterparty
        contract = (source.get("payment_details") or [None])[0]
        doc.append("payment_details", {"contract": contract.contract if contract else None, "payment_amount": amount})
    if kind == "collection":
        doc.cash_box = source.cash_box
    doc.document_amount = amount
    return doc


# ---------------------------------------------------------------- GRO-169: accounting ledger (СР-1…СР-8)
# Source: docs/бухоблік/проводки-документів.md («гроші», СР-1…СР-8). The engine of the subsystem «бухоблік» writes the
# entries only for an organization that keeps the ledger on the date of the document; the rules are registered here on import.

from beeone_app.ledger.postings import rule as _rule  # noqa: E402

DOCTYPE = "Bank Payment"


def _row(row, name):
    return row.get(name) if hasattr(row, "get") else getattr(row, name, None)


def _build(account, **values):
    """Subconto of the account: only the kinds it defines (the others are not applicable to this account)."""
    from beeone_app.ledger.postings.subconto import _account, build

    defined = {row.subconto_kind for row in _account(account).get("subconto") or []}
    return build(account, **{kind: value for kind, value in values.items() if kind in defined})


def _bank_side(doc, amount, currency_amount) -> dict:
    """Кт 311 (рахунок у гривні) / 312 (валютний) — БР; СРГК."""
    from beeone_app.company.settings import get_setting

    foreign = doc.currency != get_setting("accounting_currency")
    account = "312" if foreign else "311"
    side = {
        "cr": account,
        "cr_subconto": _build(account, bank_account=doc.bank_account, cash_flow_item=doc.get("cash_flow_item")),
        "amount": amount,
    }
    if foreign:
        side.update(currency_cr=doc.currency, currency_amount_cr=currency_amount)
    return side


def _with_bank(doc, entries: list[dict]) -> list[dict]:
    """Add the bank account credit to every entry; the payment amount is spread in proportion to the entry amounts."""
    shares = doc._bank_credit([float(entry["amount"]) for entry in entries])
    return [{**entry, **_bank_side(doc, entry["amount"], share)} for entry, share in zip(entries, shares)]


def _settlement_rule(register):
    def entries(ctx):
        from frappe.beeone.registers.record_set import RecordSet

        from beeone_app.ledger.postings.settlements import entries_from_movements

        from beeone_app.ledger.postings.fx import settlement_differences

        rows = []
        for row in RecordSet(register, ctx.doc.doctype, ctx.doc.name).read():
            data = dict(row) if hasattr(row, "keys") else {key: getattr(row, key, None) for key in row.__dict__}
            data["amount"] = abs(float(data.get("amount") or 0))
            data["amount_currency"] = abs(float(data.get("amount_currency") or 0))
            if data["amount"]:
                rows.append(data)
        entries = _with_bank(ctx.doc, entries_from_movements(ctx.doc, register, {"debt": "dr", "advance": "dr"}, movements=rows))
        # А5 (T-2823): the currency debt is closed at its book value, the difference on the date of the payment
        debts = [entry for entry, row in zip(entries, rows) if str(row.get("settlement_type") or "").lower() in ("debt", "борг")]
        return entries + settlement_differences(ctx.doc, debts, "dr")

    return entries


_rule("СР-1", DOCTYPE, operation="supplier_payment")(_settlement_rule("Supplier Settlements"))
_rule("СР-2", DOCTYPE, operation="customer_refund")(_settlement_rule("Customer Settlements"))


@_rule("СР-3", DOCTYPE, operation="tax_payment", source="table:taxes")
def _tax_payment(ctx):
    doc, row = ctx.doc, ctx.row
    account = frappe.db.get_value("Tax Kind", row.tax, "account") or "641"
    entry = {"dr": account, "dr_subconto": _build(account, tax_kind=row.tax), "amount": doc._base_amount(row.amount)}
    if not entry["amount"]:
        return []
    return [{**entry, **_bank_side(doc, entry["amount"], round(float(row.amount or 0), 2))}]


@_rule("СР-4", DOCTYPE, operation="payroll")
def _payroll(ctx):
    from frappe.beeone.registers.record_set import RecordSet

    doc = ctx.doc
    entries = []
    for row in RecordSet("Payroll Settlements", doc.doctype, doc.name).read():
        amount = abs(float(_row(row, "amount") or 0))
        if amount:
            entries.append({"dr": "661", "dr_subconto": _build("661", employee=_row(row, "employee")), "amount": amount})
    return _with_bank(doc, entries)


@_rule("СР-5", DOCTYPE, operation="cash_withdrawal")
def _cash_withdrawal(ctx):
    doc = ctx.doc
    amount = doc._base_amount(doc.get("document_amount"))
    # cash in a foreign currency goes through 334 (FOREIGN_PAIRS, T-2824)
    from beeone_app.ledger.postings import common as c

    transit = c.transit_account(doc.currency)
    entry = {"dr": transit, "dr_subconto": _build(transit, cash_flow_item=doc.get("cash_flow_item")), "amount": amount}
    if transit != "333":
        entry.update(currency_dr=doc.currency, currency_amount_dr=round(float(doc.get("document_amount") or 0), 2))
    return [{**entry, **_bank_side(doc, amount, round(float(doc.get("document_amount") or 0), 2))}]


def _exchange_legs(ctx):
    """(outgoing leg, incoming leg, outgoing value, incoming value) of an exchange, None without the receipt movement.

    The legs are valued at the NBU rate of the day of the document (T-2824): the commercial rate of the deal shows in the
    difference of the two values.
    """
    from frappe.beeone.registers.record_set import RecordSet

    from beeone_app.ledger.postings import fx_exchange as fx

    doc = ctx.doc
    received = next((row for row in RecordSet("Cash Balance", doc.doctype, doc.name).read() if _row(row, "direction") == "receipt"), None)
    if not received:
        return None
    flow = doc.get("cash_flow_item")
    paid = abs(float(doc.get("document_amount") or 0))
    credited = abs(float(_row(received, "amount_currency") or 0))
    out = fx.bank_leg(doc.get("bank_account"), doc.currency, paid, flow)
    inn = fx.bank_leg(doc.get("currency_account"), _row(received, "currency"), credited, flow)
    day = doc.get("posting_date")
    return out, inn, fx.nbu_value(doc.currency, paid, day), fx.nbu_value(_row(received, "currency"), credited, day)


@_rule("СР-6", DOCTYPE, operation="currency_exchange")
def _currency_exchange(ctx):
    from beeone_app.ledger.postings import fx_exchange as fx

    legs = _exchange_legs(ctx)
    if not legs or not legs[2]:
        return []
    return [fx.out_entry(legs[0], legs[2], ctx.doc.get("cash_flow_item"))]


@_rule("СР-6б", DOCTYPE, operation="currency_exchange")
def _currency_exchange_in(ctx):
    from beeone_app.ledger.postings import fx_exchange as fx

    legs = _exchange_legs(ctx)
    if not legs or not legs[3]:
        return []
    return [fx.in_entry(legs[1], legs[0], legs[3], ctx.doc.get("cash_flow_item"))]


@_rule("СР-6в", DOCTYPE, operation="currency_exchange")
def _currency_exchange_difference(ctx):
    from beeone_app.ledger.postings import fx_exchange as fx

    legs = _exchange_legs(ctx)
    entry = fx.difference_entry(legs[0], legs[2], legs[3], ctx.doc.get("cash_flow_item")) if legs else None
    return [entry] if entry else []


@_rule("СР-7", DOCTYPE, operation="loan_repayment")
def _loan_repayment(ctx):
    from beeone_app.company.settings import get_setting

    doc = ctx.doc
    body = round(float(doc.get("document_amount") or 0) - doc._interest(), 2)
    if body <= 0:
        return []
    from beeone_app.ledger.postings import common as c

    foreign = doc.currency != get_setting("accounting_currency")
    account = c.loan_account(doc.get("loan_contract"), foreign)
    entry = {
        "dr": account,
        "dr_subconto": _build(account, counterparty=doc.get("counterparty"), contract=doc.get("loan_contract")),
        "amount": doc._base_amount(body),
    }
    if foreign:
        entry.update(currency_dr=doc.currency, currency_amount_dr=body)
    return [{**entry, **_bank_side(doc, entry["amount"], body)}]


def _expense_rule(ctx):
    from beeone_app.ledger.resolver import account_for

    doc = ctx.doc
    amount = doc._interest() if doc.get("operation_kind") == "loan_repayment" else round(float(doc.get("document_amount") or 0), 2)
    if amount <= 0:
        return []
    item = doc.get("income_expense_item")
    account = account_for("income_expense", doc.organization, obj=item).account
    entry = {
        "dr": account,
        "dr_subconto": _build(account, income_expense_item=item),
        "amount": doc._base_amount(amount),
    }
    return [{**entry, **_bank_side(doc, entry["amount"], amount)}]


_rule("СР-8", DOCTYPE, operation="other")(_expense_rule)
_rule("СР-8", DOCTYPE, operation="loan_repayment")(_expense_rule)
