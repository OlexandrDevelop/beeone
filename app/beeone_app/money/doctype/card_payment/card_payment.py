# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Card Payment document, «Операція з платіжною карткою» (GRO-015): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-215…GRO-226.
GRO-220: the checks of the save (`validate`) and of the posting (`before_submit`); the checks of the fields, the contract,
the choices and the rows are in the @totals hooks of card_payment_form.py (T-2156 D3), the number is `name_for` (T-1410 D2).

The cashier works only with the documents of their own retail point: the retail point of the
acquiring contract (`Acquiring Terminal.retail_point`) must be the unit in the cashier's `User Default`
(warehouse). Frappe has no role inheritance, so the user is restricted only when the cashier role is the
only role that gives rights on the document.
"""

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ОК"
CASHIER_ROLE = "Касир"
# the roles that see the documents of every retail point
WIDE_ROLES = {"Бухгалтер-обліковець", "Керівник", "Менеджер з продажу", "System Manager"}


# the mandatory header fields; the labels are the field names of the document
MANDATORY = [
    ("organization", "Організація"),
    ("acquiring_terminal", "Договір еквайрингу"),
    ("counterparty", "Контрагент"),
    ("cash_flow_item", "Стаття руху грошових коштів"),
]
MESSAGE_CLOSED_PERIOD = "Дата документа в закритому періоді"
# GRO-221: the registers the document writes; «Грошові кошти» is never written (the money arrives by «Надходження на рахунок»)
ACQUIRING_REGISTER = "Acquiring Settlements"
# GRO-222: the settlements with customers, the payment calendar, the invoices for payment, the cash-basis income
MOVEMENT_REGISTERS = [
    ACQUIRING_REGISTER,
    "Customer Settlements",
    "Payment Calendar",
    "Invoices for Payment Register",
    "Income Expense Cash Basis",
    "Management Entry",
]
CUSTOMER_PAYMENT = "customer_payment"
CUSTOMER_REFUND = "customer_refund"
FAR_DATE = "9999-12-31"
REVENUE_ITEM = "sales_revenue"


def ensure_movement_registers():
    """GRO-221: declare the registers the document writes (idempotent; keeps registers declared by other parts)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Card Payment")
    wanted = MOVEMENT_REGISTERS + [name for name in current if name not in MOVEMENT_REGISTERS]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Card Payment", wanted)


def on_doctype_update():
    ensure_movement_registers()


# GRO-224: the states of the document; «Зараховано» is computed from the register and is never stored
STATUS_UNPOSTED = "Не проведений"
STATUS_POSTED = "Проведений"
STATUS_MARKED = "Позначений на видалення"


def status_of(docstatus, deletion_mark=0) -> str:
    """The state of the document: the deletion mark wins over the posting state."""
    if deletion_mark:
        return STATUS_MARKED
    return STATUS_POSTED if int(docstatus or 0) == 1 else STATUS_UNPOSTED


def is_credited(name) -> bool:
    """True when the balance of «Розрахунки з еквайрерами» for the document is 0 (credited in full).
    Receipt (payment) minus expense (refund / credit by «Надходження на рахунок»); a document without movements is not credited."""
    rows = frappe.db.sql(
        """select coalesce(sum(amount_currency), 0), count(*)
        from `tabAcquiring Settlements`
        where settlement_document_type = 'Card Payment' and settlement_document = %s""",
        (name,),
    )
    balance, count = rows[0] if rows else (0, 0)
    return bool(count) and round(float(balance or 0), 2) == 0


@frappe.whitelist()
def credited_flags(names) -> dict:
    """GRO-226: the «Зараховано» flag for the documents shown in the list; only the documents the user may read."""
    names = frappe.parse_json(names) if isinstance(names, str) else (names or [])
    visible = frappe.get_list("Card Payment", filters={"name": ["in", list(names)]}, pluck="name")
    return {name: is_credited(name) for name in visible}


def _own_point_only(user) -> bool:
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return CASHIER_ROLE in roles and not (roles & WIDE_ROLES)


def _own_terminals(user) -> list[str]:
    point = frappe.db.get_value("User Default", {"user": user}, "warehouse")
    if not point:
        return []
    return frappe.get_all("Acquiring Terminal", filters={"retail_point": point}, pluck="name", ignore_permissions=True)


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if not _own_point_only(user):
        return True
    return bool(doc.get("acquiring_terminal")) and doc.get("acquiring_terminal") in _own_terminals(user)


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if not _own_point_only(user):
        return ""
    terminals = _own_terminals(user)
    if not terminals:
        return "1=0"
    return "`tabCard Payment`.`acquiring_terminal` in ({})".format(", ".join(frappe.db.escape(t) for t in terminals))


class CardPayment(BeeOneDocument):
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
        self.check_mandatory_header()
        self.check_rate()
        self.check_period_open()

    def check_mandatory_header(self):
        for fieldname, label in MANDATORY:
            if not self.get(fieldname):
                frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)

    def check_rate(self):
        """А1: a foreign currency needs a rate on or before the document date."""
        from beeone_app.company.settings import get_setting
        from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

        if not (self.get("currency") and get_setting("accounting_currency")):
            return
        day = self.get("posting_date") or frappe.utils.today()
        if not get_rate(self.currency, day):
            frappe.throw(f"Не задано курс валюти {self.currency} на {frappe.utils.getdate(day).strftime('%d.%m.%Y')}")

    def check_period_open(self, doc=None):
        from frappe.beeone.registers import posting

        if posting.period_locked(doc or self):
            frappe.throw(MESSAGE_CLOSED_PERIOD)

    # ------------------------------------------------------------ the checks of the posting

    @property
    def status(self) -> str:
        return status_of(self.docstatus, self.get("deletion_mark"))

    def is_credited(self) -> bool:
        return is_credited(self.name)

    def before_submit(self):
        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")
        ensure_movement_registers()
        self.check_period_open()
        self.check_details_sum()
        self.warn_refund_over_paid()

    def before_cancel(self):
        self.check_period_open()
        self._credit_documents = self.credit_documents()

    def on_cancel(self):
        """GRO-223: cancelling is allowed (the movements are deleted by the platform); a warning names the «Надходження
        на рахунок» (kind «Від еквайрера») that already included the operation."""
        for name in getattr(self, "_credit_documents", None) or self.credit_documents():
            frappe.msgprint(f"Операцію включено до надходження {name}", indicator="orange")

    def credit_documents(self) -> list[str]:
        """The «Надходження на рахунок» documents with an expense of «Розрахунки з еквайрерами» for this operation."""
        if not (self.get("name") and frappe.db.exists("DocType", ACQUIRING_REGISTER)):
            return []
        return frappe.get_all(
            ACQUIRING_REGISTER,
            filters={
                "settlement_document_type": self.doctype,
                "settlement_document": self.name,
                "direction": "expense",
                "registrar_type": "Bank Receipt",
            },
            pluck="registrar",
            distinct=True,
            order_by="registrar",
        )

    def before_update_after_submit(self):
        """GRO-223, editing in place (П17): the base class reposts the document in the same transaction (the movements
        are replaced); here the period of the old and the new date and the checks of the posting are made again. A
        failed check rejects the save, so the old movements stay."""
        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")
        ensure_movement_registers()
        old = self.get_doc_before_save()
        if old is not None and old.get("posting_date") != self.get("posting_date"):
            self.check_period_open(old)
        self.check_period_open()
        self.check_details_sum()

    def check_details_sum(self):
        rows = self.get("payment_details") or []
        if not rows:
            frappe.throw("Не заповнено розшифровку платежу")
        total = round(sum(float(row.get("payment_amount") or 0) for row in rows), 2)
        if total != round(float(self.get("document_amount") or 0), 2):
            frappe.throw("Сума документа не дорівнює сумі розшифровки")

    def paid_by_card(self, settlement_document):
        """What was paid by card for the settlement document: the posted payments minus the posted refunds."""
        rows = frappe.db.sql(
            """select p.operation_kind, coalesce(sum(d.settlement_amount), 0)
            from `tabCard Payment Detail` d join `tabCard Payment` p on p.name = d.parent
            where d.settlement_document = %s and p.docstatus = 1 and p.name != %s
            group by p.operation_kind""",
            (settlement_document, self.get("name") or ""),
        )
        paid = {kind: float(amount) for kind, amount in rows}
        return paid.get("customer_payment", 0) - paid.get("customer_refund", 0)

    def warn_refund_over_paid(self):
        """A refund above what was paid by card for the settlement document is only a warning."""
        if self.get("operation_kind") != "customer_refund":
            return
        refunds = {}
        for row in self.get("payment_details") or []:
            if row.get("settlement_document"):
                refunds[row.settlement_document] = refunds.get(row.settlement_document, 0) + float(
                    row.get("settlement_amount") or 0
                )
        for document, amount in refunds.items():
            if round(amount, 2) > round(self.paid_by_card(document), 2):
                frappe.msgprint("Повернення перевищує сплачене карткою", indicator="orange")
                return

    # ------------------------------------------------------------ GRO-221: the movements

    def make_movements(self):
        result = {
            ACQUIRING_REGISTER: self.acquiring_movements(),
            "Customer Settlements": self.customer_settlement_movements(),
            "Payment Calendar": self.payment_calendar_movements(),
            "Invoices for Payment Register": self.invoice_movements(),
            "Income Expense Cash Basis": self.cash_basis_movements(),
        }
        # УП-ПК-1, УП-ПК-2: the amounts are those of the settlement movements
        from beeone_app.finance.management_postings import card_payment_entries

        result["Management Entry"] = card_payment_entries(self, result)
        return result

    def acquiring_movements(self) -> list[dict]:
        """«Розрахунки з еквайрерами»: one row from the header, always; receipt for a payment, expense (negative) for a refund.
        The commission is informative and does not change the balance; the balance is not controlled."""
        amount = round(float(self.get("document_amount") or 0), 2)
        sign = -1 if self.get("operation_kind") == "customer_refund" else 1
        rate = float(self.get("exchange_rate") or 1)
        multiplicity = int(self.get("exchange_multiplicity") or 1)
        percent = float(frappe.db.get_value("Acquiring Terminal", self.get("acquiring_terminal"), "commission_percent") or 0)
        return [
            {
                "organization": self.get("organization"),
                "acquiring_terminal": self.get("acquiring_terminal"),
                "currency": self.get("currency"),
                "settlement_document_type": self.doctype,
                "settlement_document": self.name,
                "amount_currency": sign * amount,
                "amount": sign * round(amount * rate / multiplicity, 2),
                "commission_currency": round(amount * percent / 100, 2),
                "direction": "expense" if self.get("operation_kind") == "customer_refund" else "receipt",
                "line_no": 1,
            }
        ]

    # ------------------------------------------------------------ GRO-222: settlements, calendar, invoices, cash basis

    def _base_amount(self, amount) -> float:
        """round(amount × exchange_rate / exchange_multiplicity, 2): the amount in the accounting currency."""
        from beeone_app.money.amounts import base_amount

        return base_amount(amount, self.get("exchange_rate"), self.get("exchange_multiplicity"))

    def _settlement_balance(self, row, settlement_type, by_documents) -> float:
        """The balance of the type by the contract of the row (of the settlement document of the row for a debt under
        «за документами») in the settlement currency, without this document: the balance «before the document»."""
        conditions = ["organization = %(organization)s", "contract = %(contract)s", "settlement_type = %(type)s"]
        values = {"organization": self.get("organization"), "contract": row.get("contract"), "type": settlement_type}
        if by_documents and settlement_type == "debt":
            if not row.get("settlement_document"):
                return 0.0
            conditions.append("settlement_document_type = %(kind)s and settlement_document = %(document)s")
            values.update(kind=row.get("settlement_document_type"), document=row.get("settlement_document"))
        if self.get("name"):
            conditions.append("(registrar is null or registrar != %(own)s or registrar_type != 'Card Payment')")
            values["own"] = self.name
        found = frappe.db.sql(
            f"select coalesce(sum(amount_currency), 0) from `tabCustomer Settlements` where {' and '.join(conditions)}",
            values,
        )
        return float(found[0][0]) if found else 0.0

    def customer_settlement_movements(self) -> list[dict]:
        """«Розрахунки з покупцями», from the rows of the details. Payment: expense «Борг» up to the debt, the rest is
        the receipt «Аванс» (as in «Надходження в касу»). Refund: expense «Аванс» up to the advance, the rest is the
        receipt «Борг» (as in «Видаток з каси»). The amount in the accounting currency is split in proportion, the
        rounding rest goes to the last part. Zero rows are dropped by the platform (FND-006)."""
        from beeone_app.money.amounts import share, split_debt_advance

        refund = self.get("operation_kind") == CUSTOMER_REFUND
        if self.get("operation_kind") not in (CUSTOMER_PAYMENT, CUSTOMER_REFUND):
            return []
        first, second = ("advance", "debt") if refund else ("debt", "advance")
        result = []
        for row in self.get("payment_details") or []:
            payment = round(float(row.get("payment_amount") or 0), 2)
            settlement = round(float(row.get("settlement_amount") or 0), 2)
            if payment <= 0 or settlement <= 0 or not row.get("contract"):
                continue
            by_documents = frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") == "by_documents"
            if by_documents and not refund:
                parts = [(row.get("settlement_type") or "debt", settlement)]
            else:
                names = {"debt": first, "advance": second}
                balance = self._settlement_balance(row, first, by_documents)
                parts = [
                    (names[kind], round(float(amount), 2)) for kind, amount in split_debt_advance(settlement, balance)
                ]
            total_base = self._base_amount(payment)
            left_base = total_base
            for index, (settlement_type, part) in enumerate(parts):
                amount = left_base if index == len(parts) - 1 else share(total_base, part, settlement)
                left_base = round(left_base - amount, 2)
                receipt = (settlement_type == "advance") != refund
                sign = 1 if receipt else -1
                if by_documents and settlement_type == "debt":
                    document_type, document = row.get("settlement_document_type"), row.get("settlement_document")
                elif settlement_type == "advance" and (by_documents or not refund):
                    document_type, document = self.doctype, self.get("name")
                else:
                    document_type, document = None, None
                result.append(
                    {
                        "organization": self.get("organization"),
                        "counterparty": self.get("counterparty"),
                        "contract": row.contract,
                        "settlement_document_type": document_type,
                        "settlement_document": document,
                        "customer_order": row.get("order") or None,
                        "settlement_type": settlement_type,
                        "amount_currency": sign * part,
                        "amount": sign * amount,
                        "direction": "receipt" if receipt else "expense",
                    }
                )
        return result

    def _plan_balances(self, order) -> list[tuple]:
        """The positive rest of the plan of the order by dates: [(payment_date, amount_currency)], the earliest first."""
        from frappe.beeone.registers import query

        rows = query.balance(
            "Payment Calendar",
            at=FAR_DATE,
            filters={"organization": self.get("organization"), "direction": "receipt", "planning_document": order},
            group_by=["payment_date"],
            resources=["amount_currency"],
        )
        plan = [(frappe.utils.getdate(row["payment_date"]), float(row.get("amount_currency") or 0)) for row in rows]
        return sorted(item for item in plan if item[1] > 0)

    def payment_calendar_movements(self) -> list[dict]:
        """«Платіжний календар»: a payment with `order` in the row clears the plan of the order from the earliest date
        with a rest (FIFO); an overpayment stays on the last date, or on the document date when there is no plan.
        Not written for a refund."""
        if self.get("operation_kind") != CUSTOMER_PAYMENT:
            return []
        orders = {}
        for row in self.get("payment_details") or []:
            if not row.get("order"):
                continue
            group = orders.setdefault((row.get("order_type"), row.order), {"contract": row.get("contract"), "amount": 0.0})
            group["amount"] += float(row.get("payment_amount") or 0)
        result = []
        for (order_type, order), group in orders.items():
            left = round(group["amount"], 2)
            parts = []
            last_date = self.get("posting_date")
            for date, rest in self._plan_balances(order):
                last_date = date
                part = min(left, round(rest, 2))
                if part > 0:
                    parts.append((date, part))
                    left = round(left - part, 2)
                if left <= 0:
                    break
            if left > 0:
                parts.append((last_date, left))
            for date, part in parts:
                result.append(
                    {
                        "payment_date": date,
                        "organization": self.get("organization"),
                        "direction": "receipt",
                        "cash_flow_item": self.get("cash_flow_item"),
                        "counterparty": self.get("counterparty"),
                        "contract": group["contract"],
                        "planning_document_type": order_type,
                        "planning_document": order,
                        "currency": self.get("currency"),
                        "amount_currency": -part,
                        "amount": -self._base_amount(part),
                        "movement": "expense",
                    }
                )
        return result

    def invoice_movements(self) -> list[dict]:
        """«Рахунки на оплату»: an expense by the invoice of the row on its settlement amount; payments only."""
        if self.get("operation_kind") != CUSTOMER_PAYMENT:
            return []
        result = []
        for row in self.get("payment_details") or []:
            if not row.get("invoice"):
                continue
            invoice_type = row.get("invoice_type") or "Sales Invoice for Payment"
            currency = frappe.db.get_value(invoice_type, row.invoice, "currency") or self.get("currency")
            result.append(
                {
                    "organization": self.get("organization"),
                    "invoice": row.invoice,
                    "counterparty": self.get("counterparty"),
                    "currency": currency,
                    "amount": -round(float(row.get("settlement_amount") or 0), 2),
                    "direction": "expense",
                }
            )
        return result

    def cash_basis_movements(self) -> list[dict]:
        """«Доходи і витрати касовим методом»: the income without VAT per row of a payment, the item «Виручка від
        реалізації», the settlement document of the row; only when `use_cash_basis_reporting` is on."""
        from beeone_app.company.settings import is_enabled

        if self.get("operation_kind") != CUSTOMER_PAYMENT or not is_enabled("use_cash_basis_reporting"):
            return []
        item = frappe.db.get_value("Income Expense Item", {"predefined_id": REVENUE_ITEM})
        rows = []
        for row in self.get("payment_details") or []:
            net = round(float(row.get("payment_amount") or 0) - float(row.get("vat_amount") or 0), 2)
            if net <= 0:
                continue
            rows.append(
                {
                    "organization": self.get("organization"),
                    "business_line": self.get("business_line"),
                    "payment_document_type": self.doctype,
                    "payment_document": self.get("name"),
                    "income_expense_item": item,
                    "settlement_document_type": row.get("settlement_document_type"),
                    "settlement_document": row.get("settlement_document"),
                    "income": self._base_amount(net),
                    "direction": "receipt",
                }
            )
        return rows
