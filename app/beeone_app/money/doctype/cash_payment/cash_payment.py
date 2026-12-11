# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Cash Payment document, «Видаток з каси» (GRO-011): structure, numbering, rights.

Field behaviour, checks, movements and states are added by GRO-120…GRO-136.

The cashier works only with the documents of the cash box where they are the cashier: `Cash Box.cashier`
is the employee whose `Employee.user` is the session user. Frappe has no role inheritance, so the user is
restricted only when the cashier role is the only role that gives rights on the document.
"""

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.money import settlement_account

DEFAULT_PREFIX = "ВКО"
CASHIER_ROLE = "Касир"
# the roles that see the documents of every cash box
WIDE_ROLES = {"Бухгалтер-обліковець", "Керівник", "Менеджер з продажу", "System Manager"}


# GRO-122: the mandatory header fields (always) and by kind; the labels are the field names of the document
LABELS = {
    "organization": "Організація",
    "cash_box": "Каса",
    "operation_kind": "Вид операції",
    "cash_flow_item": "Стаття руху грошових коштів",
    "counterparty": "Контрагент",
    "advance_holder": "Підзвітна особа",
    "payroll_sheet": "Відомість",
    "bank_account": "Банківський рахунок (куди)",
    "income_expense_item": "Стаття доходів і витрат",
    "business_line": "Напрям діяльності",
}
MANDATORY = [(name, LABELS[name]) for name in ("organization", "cash_box", "operation_kind", "cash_flow_item")]
KIND_MANDATORY = {
    "advance_holder": ("advance_issue",),
    "payroll_sheet": ("payroll",),
    "bank_account": ("to_bank",),
    "income_expense_item": ("other",),
    "business_line": ("other",),
}


# GRO-125: the checks of the posting added by other tasks (GRO-133: the payment request); each is called with the document
SUBMIT_CHECKS = []


def register_submit_check(check):
    """Connect a check of the posting: `check(doc)` throws when the document must not be posted."""
    if check not in SUBMIT_CHECKS:
        SUBMIT_CHECKS.append(check)
    return check


MOVEMENT_REGISTERS = [
    "Cash Balance",
    "Payment Calendar",
    "Supplier Settlements",
    "Customer Settlements",
    "Advance Holder Settlements",
    "Payroll Settlements",
    "Income Expense",
    "Income Expense Cash Basis",
    "Budget Settlement",
    "Tax Book Entry",
    "VAT First Event",
    "Management Entry",
]


def ensure_movement_registers():
    """GRO-127: declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Cash Payment")
    wanted = MOVEMENT_REGISTERS + [name for name in current if name not in MOVEMENT_REGISTERS]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Cash Payment", wanted)


def on_doctype_update():
    ensure_movement_registers()


def _is_accountant(user=None):
    roles = set(frappe.get_roles(user or frappe.session.user))
    return bool(roles & {"Бухгалтер-обліковець", "System Manager"})


def _lock_date(doc):
    """The latest lock date of the Period Lock records that close the day of the document."""
    filters = [["organization", "=", doc.organization]]
    records = frappe.get_all("Period Lock", filters=filters, pluck="lock_date")
    if not records:
        records = frappe.get_all("Period Lock", filters=[["organization", "is", "not set"]], pluck="lock_date")
    day = frappe.utils.getdate(doc.posting_date or frappe.utils.today())
    dates = [frappe.utils.getdate(d) for d in records if frappe.utils.getdate(d) >= day]
    return max(dates) if dates else day


def _own_box_only(user) -> bool:
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return CASHIER_ROLE in roles and not (roles & WIDE_ROLES)


def _own_boxes(user) -> list[str]:
    return frappe.get_all(
        "Cash Box",
        filters={"cashier": ["in", frappe.get_all("Employee", filters={"user": user}, pluck="name", ignore_permissions=True) or [""]]},
        pluck="name",
        ignore_permissions=True,
    )


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if not _own_box_only(user):
        return True
    return bool(doc.get("cash_box")) and doc.get("cash_box") in _own_boxes(user)


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if not _own_box_only(user):
        return ""
    boxes = _own_boxes(user)
    if not boxes:
        return "1=0"
    return "`tabCash Payment`.`cash_box` in ({})".format(", ".join(frappe.db.escape(box) for box in boxes))


class CashPayment(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def check_permission(self, permtype="write", *args, **kwargs):
        """GRO-122: a posted document is not deleted; the platform text is replaced with the BeeOne one."""
        if permtype == "delete" and self.docstatus == 1:
            frappe.throw("Спочатку скасуйте проведення")
        return super().check_permission(permtype, *args, **kwargs)

    def on_trash(self):
        if self.docstatus == 1:
            frappe.throw("Спочатку скасуйте проведення")

    # ------------------------------------------------------------ GRO-125: checks of the posting

    def before_submit(self):
        ensure_movement_registers()
        self.check_not_deleted()
        self.check_period_open()
        self.check_details_sum()
        self.check_cash_balance()
        self.check_payroll_balance()
        self.check_row_documents()
        self.check_counterparty_limit()
        for check in SUBMIT_CHECKS:
            check(self)

    def before_cancel(self):
        self.check_period_open()

    def before_update_after_submit(self):
        """GRO-131, editing in place (П17): the base class reposts the document in the same transaction (the movements
        are replaced); here the period of the old and the new date and the cash balance are checked again.
        A failed check rejects the save, so the old movements stay."""
        self.check_not_deleted()
        ensure_movement_registers()
        old = self.get_doc_before_save()
        if old is not None and old.get("posting_date") != self.get("posting_date"):
            self.check_period_open(old)
        self.check_period_open()
        self.check_details_sum()
        self.check_cash_balance()
        self.check_payroll_balance()
        self.check_row_documents()
        self.check_counterparty_limit()
        for check in SUBMIT_CHECKS:
            check(self)

    def before_rename(self, old, new, merge=False):
        """GRO-131: the number of a posted document is changed only by the Керівник."""
        if self.docstatus == 1 and "Керівник" not in frappe.get_roles() and frappe.session.user != "Administrator":
            frappe.throw("Змінити номер проведеного документа може лише Керівник")

    def on_cancel(self):
        """GRO-126: the balance of the following days grows; over the cash limit only warns (the register rows are already removed)."""
        from beeone_app.money.cash_limits import cash_box_limit_warning

        text = cash_box_limit_warning(self.get("cash_box"), self.get("posting_date"))
        if text:
            frappe.msgprint(text, indicator="orange")

    def check_counterparty_limit(self):
        """GRO-126: the daily cash settlements with the counterparty (receipts + payments) within the limit; only for kinds with a counterparty."""
        from beeone_app.money.cash_limits import check_counterparty_daily_limit
        from beeone_app.money.doctype.cash_payment.cash_payment_form import TABLE_KINDS

        if self.get("operation_kind") not in TABLE_KINDS:
            return
        check_counterparty_daily_limit(
            self.organization,
            self.get("counterparty"),
            self.get("posting_date"),
            self._base_amount(self.get("document_amount")),
            exclude_registrar=self.name,
        )

    def check_not_deleted(self):
        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")

    def check_period_open(self, doc=None):
        from frappe.beeone.registers import posting

        doc = doc or self
        if posting.period_locked(doc):
            frappe.throw(f"Дата документа в закритому періоді ({_lock_date(doc)}); зміна неможлива")

    def check_details_sum(self):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import TABLE_KINDS

        if self.get("operation_kind") not in TABLE_KINDS:
            return
        rows = self.get("payment_details") or []
        if not rows:
            frappe.throw("Не заповнено розшифровку платежу")
        total = round(sum(float(row.get("payment_amount") or 0) for row in rows), 2)
        if total != round(float(self.get("document_amount") or 0), 2):
            frappe.throw("Сума документа не дорівнює сумі розшифровки платежу")

    def check_cash_balance(self):
        """The balance of the cash box at the moment of the document (the earlier posted documents) covers the amount."""
        from frappe.beeone.registers import posting

        moment = posting.document_moment(self)
        balance = float(
            frappe.db.sql(
                """select coalesce(sum(amount_currency), 0) from `tabCash Balance`
                where organization = %(organization)s and cash_kind = 'cash' and cash_account = %(box)s
                and currency = %(currency)s and registrar != %(name)s
                and (posting_date < %(date)s or (posting_date = %(date)s and coalesce(posting_time, '00:00:00') <= %(time)s))""",
                {
                    "organization": self.organization,
                    "box": self.cash_box,
                    "currency": self.currency,
                    "name": self.name or "",
                    "date": moment.date,
                    "time": moment.time,
                },
            )[0][0]
            or 0
        )
        balance = round(balance, 2)
        amount = round(float(self.get("document_amount") or 0), 2)
        from beeone_app.money.balances import allow

        # GRO-132: a negative cash balance is posted only by the Керівник (the right of the register control, GRO-300)
        if amount > balance and not allow():
            frappe.throw(f"Недостатньо коштів у касі „{self.cash_box}“: залишок {balance:.2f}, потрібно {amount:.2f}")

    def check_payroll_balance(self):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import payroll_sheet_balance

        if self.get("operation_kind") != "payroll" or not self.get("payroll_sheet"):
            return
        if round(float(self.get("document_amount") or 0), 2) > round(payroll_sheet_balance(self.payroll_sheet), 2):
            frappe.throw("Сума перевищує залишок до виплати за відомістю")

    def check_row_documents(self):
        """The order is not cancelled, the invoice is posted, the mode «by documents» has the settlement document."""
        from beeone_app.money.doctype.cash_payment.cash_payment_form import TABLE_KINDS

        if self.get("operation_kind") not in TABLE_KINDS:
            return
        for row in self.get("payment_details") or []:
            if row.get("order") and row.get("order_type"):
                state = frappe.db.get_value(row.order_type, row.order, "order_state")
                state_doctype = f"{row.order_type} State"
                if state and frappe.db.get_value(state_doctype, state, "state_group") == "canceled":
                    frappe.throw(f"Замовлення „{row.order}“ у стані „Скасоване“")
            if row.get("invoice") and row.get("invoice_type"):
                if frappe.db.get_value(row.invoice_type, row.invoice, "docstatus") != 1:
                    frappe.throw(f"Рахунок „{row.invoice}“ не проведений")
            if (
                row.get("contract")
                and row.get("settlement_type") == "debt"
                and not row.get("settlement_document")
                and frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") == "by_documents"
            ):
                frappe.throw(f"У рядку {row.idx} не вибрано документ розрахунків")

    def validate(self):
        self.clear_foreign_fields()
        self.check_header()
        self.check_rate()
        self.check_rows()
        self.check_amounts()

    # ------------------------------------------------------------ GRO-122: header checks

    def clear_foreign_fields(self):
        """The fields that do not belong to the operation kind are cleared silently."""
        from beeone_app.money.doctype.cash_payment.cash_payment_form import KIND_FIELDS, TABLE_KINDS

        kind = self.get("operation_kind")
        for fieldname, kinds in KIND_FIELDS.items():
            if kind not in kinds:
                self.set(fieldname, None)
        if kind not in TABLE_KINDS:
            self.set("payment_details", [])

    def check_header(self):
        self.check_mandatory_header()
        self.check_kind()
        self.check_organization_and_box()
        self.check_rate_values()
        self.check_counterparty()
        self.check_advance_holder()
        self.check_payroll_sheet()
        self.check_bank_account()
        self.check_items()
        self.check_charge()
        self.check_amount()
        self.check_date()
        self.check_number()

    def check_mandatory_header(self):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import TABLE_KINDS

        def missing(label):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)

        for fieldname, label in MANDATORY:
            if not self.get(fieldname):
                missing(label)
        kind = self.operation_kind
        for fieldname, kinds in KIND_MANDATORY.items():
            if kind in kinds and not self.get(fieldname):
                missing(LABELS[fieldname])
        if not self.get("issued_to"):
            frappe.throw("Вкажіть, кому видано кошти", frappe.MandatoryError)
        if kind in TABLE_KINDS and not self.get("counterparty"):
            missing(LABELS["counterparty"])

    def check_kind(self):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import (
            MESSAGE_KIND,
            RESTRICTED_KINDS,
            _kind_options_enabled,
        )

        kind = self.operation_kind
        if not _kind_options_enabled(kind):
            frappe.throw(MESSAGE_KIND)
        if kind in RESTRICTED_KINDS:
            before = None if self.is_new() else self.get_doc_before_save()
            if (before is None or before.operation_kind != kind) and not _is_accountant():
                frappe.throw(
                    "Видачу під звіт і виплату зарплати може створювати лише бухгалтер-обліковець", frappe.PermissionError
                )

    def check_organization_and_box(self):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import (
            MESSAGE_CASH_BOX,
            MESSAGE_ORGANIZATION,
            allowed_values,
        )

        allowed = allowed_values("Organization")
        if allowed is not None and self.organization not in allowed:
            frappe.throw(MESSAGE_ORGANIZATION, frappe.PermissionError)
        box = frappe.db.get_value("Cash Box", self.cash_box, ["organization", "currency"], as_dict=True)
        if not box or box.organization != self.organization:
            frappe.throw(MESSAGE_CASH_BOX)
        if self.get("currency") != box.currency:
            frappe.throw("Валюта документа має збігатися з валютою каси")

    def check_rate_values(self):
        if float(self.get("exchange_rate") or 0) <= 0:
            frappe.throw("Курс має бути більшим за нуль")
        if int(self.get("exchange_multiplicity") or 0) < 1:
            frappe.throw("Кратність має бути не меншою за 1")

    def check_counterparty(self):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import COUNTERPARTY_FLAGS

        if not self.get("counterparty"):
            return
        # «Інші розрахунки з контрагентами» has a counterparty without the supplier / customer flag
        flag = COUNTERPARTY_FLAGS.get(self.operation_kind)
        values = frappe.db.get_value("Counterparty", self.counterparty, ["is_group"] + ([flag] if flag else []), as_dict=True)
        if not values:
            return
        if values.is_group:
            frappe.throw(f"„{self.counterparty}“ — група, вибрати можна лише елемент")
        if flag and not values.get(flag):
            sign = "Постачальник" if flag == "is_supplier" else "Покупець"
            frappe.throw(f"Контрагент „{self.counterparty}“ не має ознаки „{sign}“")

    def check_advance_holder(self):
        if not self.get("advance_holder"):
            return
        organization, dismissal = frappe.db.get_value(
            "Employee", self.advance_holder, ["organization", "dismissal_date"]
        ) or (None, None)
        gone = dismissal and frappe.utils.getdate(dismissal) < frappe.utils.getdate(self.posting_date or frappe.utils.today())
        if organization != self.organization or gone:
            frappe.throw("Співробітник не працює в організації на дату документа")

    def check_payroll_sheet(self):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import PAYROLL_STATES, payroll_sheet_balance

        if not self.get("payroll_sheet"):
            return
        values = frappe.db.get_value(
            "Payroll Statement", self.payroll_sheet, ["organization", "state", "payout_method"], as_dict=True
        )
        if (
            not values
            or values.organization != self.organization
            or values.state not in PAYROLL_STATES
            or values.payout_method != "cash"
        ):
            frappe.throw(
                f"Відомість „{self.payroll_sheet}“ не підходить: потрібна затверджена відомість організації з виплатою готівкою"
            )
        balance = payroll_sheet_balance(self.payroll_sheet)
        if balance <= 0:
            frappe.throw(f"За відомістю „{self.payroll_sheet}“ немає залишку до виплати")
        if float(self.get("document_amount") or 0) > balance + 0.005:
            frappe.throw("Сума перевищує залишок до виплати за відомістю")

    def check_bank_account(self):
        if not self.get("bank_account"):
            return
        values = frappe.db.get_value(
            "Bank Account", self.bank_account, ["owner", "is_closed", "currency"], as_dict=True
        )
        if not values or values.owner != self.organization or values.is_closed:
            frappe.throw("Рахунок не належить організації або закритий")
        if values.currency != self.currency:
            frappe.throw("Валюта рахунку має збігатися з валютою каси")

    def check_items(self):
        item = self.get("cash_flow_item")
        direction = frappe.db.get_value("Cash Flow Item", item, "direction") if item else None
        if direction == "receipt":
            title = frappe.db.get_value("Cash Flow Item", item, "title") or item
            frappe.throw(f"Стаття „{title}“ призначена для надходжень")
        if self.get("income_expense_item"):
            values = frappe.db.get_value(
                "Income Expense Item", self.income_expense_item, ["item_kind", "is_group"], as_dict=True
            )
            if values and (values.item_kind != "expense" or values.is_group):
                frappe.throw("Стаття не є статтею витрат")

    def check_charge(self):
        if self.get("charge_kind") and not self.get("tax_period"):
            frappe.throw("Вкажіть податковий період")
        if self.get("tax_period"):
            self.tax_period = frappe.utils.get_first_day(self.tax_period)
            if frappe.utils.getdate(self.tax_period) > frappe.utils.getdate(self.posting_date or frappe.utils.today()):
                frappe.throw("Податковий період не може бути пізніше дати документа")

    def check_amount(self):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import TABLE_KINDS

        if self.operation_kind in TABLE_KINDS:
            if not self.get("payment_details"):
                return  # an empty table is refused at the posting: «Не заповнено розшифровку платежу»
            amount = sum(float(row.get("payment_amount") or 0) for row in self.get("payment_details") or [])
        else:
            amount = float(self.get("document_amount") or 0)
        if amount <= 0:
            frappe.throw("Сума документа має бути більшою за нуль")

    def check_date(self):
        from frappe.beeone.registers import posting

        from beeone_app.company.settings import get_setting

        day = frappe.utils.getdate(self.posting_date or frappe.utils.today())
        start = get_setting("accounting_start_date")
        if start and day < frappe.utils.getdate(start):
            frappe.throw(f"Дата документа раніше дати початку обліку ({frappe.utils.getdate(start)})")
        if posting.period_locked(self):
            until = _lock_date(self)
            frappe.throw(f"Дата документа в закритому періоді ({until}); зміна неможлива")

    def check_number(self):
        """The number is unique within the organization and the year."""
        if not self.get("name"):
            return
        year = str(self.posting_date or frappe.utils.today())[:4]
        for other in frappe.get_all(
            self.doctype,
            filters={"name": self.name, "organization": self.organization},
            fields=["name", "posting_date"],
        ):
            if other.name == self.name and self.is_new() and str(other.posting_date)[:4] == year:
                frappe.throw(f"Документ з номером {self.name} вже існує")

    def check_rows(self):
        """GRO-123: the contract of every row belongs to the counterparty, the organization and the kind; the linked
        order, settlement document and invoice belong to the contract / counterparty."""
        from beeone_app.money.doctype.cash_payment.cash_payment_form import (
            CONTRACT_KINDS,
            TABLE_KINDS,
            _link_contract,
            settlement_document_debt,
        )

        from beeone_app.company.settings import get_setting

        if self.get("operation_kind") not in TABLE_KINDS or not get_setting("use_contracts"):
            return
        for row in self.get("payment_details") or []:
            if not row.get("contract"):
                frappe.throw(f"У рядку {row.idx} не вибрано договір")
            values = frappe.db.get_value(
                "Counterparty Contract",
                row.contract,
                ["counterparty", "organization", "contract_kind", "deletion_mark"],
                as_dict=True,
            )
            if (
                not values
                or values.deletion_mark
                or values.counterparty != self.get("counterparty")
                or values.organization != self.get("organization")
                or values.contract_kind != CONTRACT_KINDS[self.operation_kind]
            ):
                frappe.throw(f"Договір „{row.contract}“ не належить контрагенту / організації / виду операції")
            if row.get("order") and _link_contract(row.order_type, row.order) not in (None, row.contract):
                frappe.throw(f"Замовлення „{row.order}“ не належить договору")
            if row.get("invoice"):
                invoice_counterparty = frappe.db.get_value(row.invoice_type, row.invoice, "counterparty")
                if invoice_counterparty and invoice_counterparty != self.get("counterparty"):
                    frappe.throw("Рахунок не належить контрагенту")
            if (
                row.get("settlement_document")
                and row.get("settlement_type") == "debt"
                and settlement_document_debt(self, row.settlement_document) <= 0
            ):
                frappe.throw("Документ розрахунків не має боргу")

    def check_amounts(self):
        """GRO-124: the amounts of the rows are positive, the VAT rate is active and filled for a VAT payer, the VAT is
        inside the payment amount."""
        from beeone_app.money.doctype.cash_payment.cash_payment_form import TABLE_KINDS, is_vat_payer

        if self.get("operation_kind") not in TABLE_KINDS:
            return
        payer = is_vat_payer(self.get("organization"), self.posting_date or frappe.utils.today())
        for row in self.get("payment_details") or []:
            if float(row.get("payment_amount") or 0) <= 0:
                frappe.throw(f"Сума платежу в рядку {row.idx} має бути більшою за нуль")
            if float(row.get("settlement_amount") or 0) <= 0:
                frappe.throw(f"Сума розрахунків у рядку {row.idx} має бути більшою за нуль")
            if float(row.get("settlement_rate") or 0) <= 0:
                frappe.throw(f"Курс розрахунків у рядку {row.idx} має бути більшим за нуль")
            if int(row.get("settlement_multiplicity") or 0) < 1:
                frappe.throw(f"Кратність у рядку {row.idx} має бути не меншою за 1")
            if payer and not row.get("vat_rate"):
                frappe.throw(f"Не вибрано ставку ПДВ у рядку {row.idx}")
            if row.get("vat_rate") and frappe.db.get_value("VAT Rate", row.vat_rate, "disabled"):
                frappe.throw("Ставку ПДВ вимкнено")
            if not 0 <= float(row.get("vat_amount") or 0) <= float(row.get("payment_amount") or 0):
                frappe.throw(f"ПДВ у рядку {row.idx} має бути від нуля до суми платежу")

    def check_rate(self):
        """А1: a foreign currency needs a rate on or before the document date."""
        from beeone_app.company.settings import get_setting
        from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

        if not get_setting("accounting_currency"):
            return
        if self.currency and not get_rate(self.currency, self.posting_date or frappe.utils.today()):
            date = str(self.posting_date or frappe.utils.today())[:10]
            frappe.throw(f"Не задано курс валюти {self.currency} на {date}")

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    # ------------------------------------------------------------ GRO-127: cash and payment calendar movements

    def _base_amount(self, amount) -> float:
        """The amount in the accounting currency at the rate of the document."""
        from beeone_app.money.amounts import base_amount

        return base_amount(amount, self.get("exchange_rate"), self.get("exchange_multiplicity"))

    def cash_movement(self) -> dict:
        """One expense row of «Грошові кошти» from the header (always)."""
        amount = round(float(self.get("document_amount") or 0), 2)
        return {
            "organization": self.organization,
            "cash_kind": "cash",
            "cash_account_type": "Cash Box",
            "cash_account": self.cash_box,
            "currency": self.currency,
            "amount_currency": -amount,
            "amount": -self._base_amount(amount),
            "cash_flow_item": self.get("cash_flow_item"),
            "counterparty": self.get("counterparty"),
            "direction": "expense",
        }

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

    # ------------------------------------------------------------ GRO-129: advance holders, personnel, incomes and expenses

    def advance_movements(self) -> list[dict]:
        """«Розрахунки з підзвітними особами»: the issue is a receipt, the settlement document is this document."""
        if self.get("operation_kind") != "advance_issue":
            return []
        amount = round(float(self.get("document_amount") or 0), 2)
        return [
            {
                "organization": self.organization,
                "employee": self.get("advance_holder"),
                "currency": self.currency,
                "settlement_document_type": "Cash Payment",
                "settlement_document": self.name,
                "amount_currency": amount,
                "amount": self._base_amount(amount),
                "direction": "receipt",
            }
        ]

    def payroll_movements(self) -> list[dict]:
        from beeone_app.payroll.deposits import is_deposit_payment
        from beeone_app.payroll.statement_payments import distribute

        if self.get('operation_kind') != 'payroll' or not self.get('payroll_sheet') or is_deposit_payment(self):
            return []
        period = frappe.db.get_value('Payroll Statement', self.payroll_sheet, 'pay_period')
        return [dict(organization=self.organization, employee=r['employee'], pay_period=period,
            amount=-self._base_amount(r['amount']), direction='expense')
            for r in distribute(self.payroll_sheet, self.document_amount, exclude=(self.doctype, self.name))]

    def income_expense_movements(self) -> list[dict]:
        """«Доходи і витрати»: the kind «Інше» is an expense by the item and the business line of the document."""
        if self.get("operation_kind") != "other":
            return []
        return [
            {
                "organization": self.organization,
                "business_line": self.get("business_line"),
                "income_expense_item": self.get("income_expense_item"),
                "expense": self._base_amount(self.get("document_amount")),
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
        if kind not in ("supplier_payment", "other") or not is_enabled("use_cash_basis_reporting"):
            return []
        base = {"organization": self.organization, "direction": "expense", "payment_document_type": "Cash Payment", "payment_document": self.name}
        if kind == "other":
            return [
                {
                    **base,
                    "business_line": self.get("business_line"),
                    "income_expense_item": self.get("income_expense_item"),
                    "expense": self._base_amount(self.get("document_amount")),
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

    # ------------------------------------------------------------ GRO-128: settlements with suppliers and customers

    def _settlement_balance(self, register, row, settlement_type, by_documents) -> tuple[float, float]:
        """(amount in the settlement currency, amount) of the type by the contract of the row (of the settlement
        document under «за документами»), without this document: the balance «before the document»."""
        from frappe.beeone.registers import posting

        conditions = ["organization = %(organization)s", "contract = %(contract)s", "settlement_type = %(type)s"]
        values = {"organization": self.organization, "contract": row.contract, "type": settlement_type}
        if by_documents and settlement_type == "debt":
            if not row.get("settlement_document"):
                return 0.0, 0.0  # an advance row of the mode «за документами» clears no debt
            conditions.append("settlement_document_type = %(kind)s and settlement_document = %(document)s")
            values.update(kind=row.get("settlement_document_type"), document=row.settlement_document)
        # T-2823: the balance at the moment of the document — a back-dated payment does not clear a later debt
        moment = posting.document_moment(self)
        conditions.append(
            "(posting_date < %(date)s or (posting_date = %(date)s and coalesce(posting_time, '00:00:00') <= %(time)s))"
        )
        values.update(date=moment.date, time=moment.time)
        if self.get("name"):
            conditions.append("(registrar is null or registrar != %(own)s or registrar_type != 'Cash Payment')")
            values["own"] = self.name
        found = frappe.db.sql(
            f"select coalesce(sum(amount_currency), 0), coalesce(sum(amount), 0) from `tab{register}` "
            f"where {' and '.join(conditions)}",
            values,
        )
        return (float(found[0][0]), float(found[0][1])) if found else (0.0, 0.0)

    def _settlement_row(self, row, order_field, direction, settlement_type, share, settlement_amount, by_documents) -> dict:
        """One row of the register: an expense is negative, a receipt positive; `share` is the part of the row amount."""
        amount = self._base_amount(share)
        if by_documents and settlement_type == "debt":
            document_type, document = row.get("settlement_document_type"), row.get("settlement_document")
        elif by_documents:
            document_type, document = "Cash Payment", self.name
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
            "amount": sign * amount,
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
            balance, _ = self._settlement_balance(register, row, close_type, by_documents)
            take = round(min(settlement, max(balance, 0)), 2)
            closed_payment = share(payment, take, settlement) if take else 0
            if take > 0:
                rows.append(self._settlement_row(row, order_field, "expense", close_type, closed_payment, take, by_documents))
            if round(settlement - take, 2) > 0:
                rows.append(
                    self._settlement_row(
                        row, order_field, "receipt", open_type, round(payment - closed_payment, 2), settlement - take, by_documents
                    )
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

    # ------------------------------------------------------------ GRO-130: budget, income and expense book, VAT first event

    def budget_movements(self) -> list[dict]:
        """«Розрахунки з бюджетом»: a tax or contribution paid in cash is a receipt `paid`; only an organization without accounting."""
        if self.get("operation_kind") != "other" or not self.get("charge_kind"):
            return []
        from beeone_app.ledger.policy import ledger_enabled_on

        if ledger_enabled_on(self.organization, self.posting_date):
            return []
        return [
            {
                "organization": self.organization,
                "charge_kind": self.charge_kind,
                "tax_period": self.get("tax_period"),
                "source_document_type": "Cash Payment",
                "source_document": self.name,
                "accrued": 0,
                "paid": self._base_amount(self.get("document_amount")),
                "direction": "receipt",
            }
        ]

    def tax_book_movements(self) -> list[dict]:
        """«Книга обліку доходів і витрат»: the own SSC of a sole proprietor on the general system is an expense on the
        payment date; other taxes are not written (only the budget movement)."""
        if self.get("operation_kind") != "other" or self.get("charge_kind") != "ssc_self":
            return []
        from beeone_app.retail import tax_adapter

        if tax_adapter.book_kind(self.organization, self.posting_date) != "fop_general":
            return []
        return [
            {
                "organization": self.organization,
                "entry_kind": "expense",
                "source_document_type": "Cash Payment",
                "source_document": self.name,
                "counterparty": self.get("counterparty"),
                "item": frappe.db.get_value("Income Expense Item", {"predefined_id": "social_contributions"}),
                "amount": self._base_amount(self.get("document_amount")),
                "vat_amount": 0,
                "entry_date": self.posting_date,
                "is_manual": 0,
                "direction": "receipt",
            }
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
                    "event_document_type": "Cash Payment",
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

    def make_movements(self):
        result = {
            "Cash Balance": [self.cash_movement()],
            "Payment Calendar": self.calendar_movements(),
            "Supplier Settlements": self.supplier_settlement_movements(),
            "Customer Settlements": self.customer_settlement_movements(),
            "Advance Holder Settlements": self.advance_movements(),
            "Payroll Settlements": self.payroll_movements(),
            "Income Expense": self.income_expense_movements(),
            "Income Expense Cash Basis": self.cash_basis_movements(),
            "Budget Settlement": self.budget_movements(),
            "Tax Book Entry": self.tax_book_movements(),
            "VAT First Event": self.first_event_movements(),
        }
        from beeone_app.money import cash_management

        result["Management Entry"] = cash_management.management_entries(self, result, receipt=False) + settlement_account.management_entries(
            self, result, receipt=False
        )
        return result
