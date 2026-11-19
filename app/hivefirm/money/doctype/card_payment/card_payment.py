# Copyright (c) 2026, HiveFirm contributors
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

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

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
MOVEMENT_REGISTERS = [ACQUIRING_REGISTER]


def ensure_movement_registers():
    """GRO-221: declare the registers the document writes (idempotent; keeps registers declared by other parts)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Card Payment")
    wanted = MOVEMENT_REGISTERS + [name for name in current if name not in MOVEMENT_REGISTERS]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from hivefirm.hooks import ensure_document_movements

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
        """select coalesce(sum(case when direction = 'expense' then -amount_currency else amount_currency end), 0), count(*)
        from `tabAcquiring Settlements`
        where settlement_document_type = 'Card Payment' and settlement_document = %s""",
        (name,),
    )
    balance, count = rows[0] if rows else (0, 0)
    return bool(count) and round(float(balance or 0), 2) == 0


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


class CardPayment(HiveFirmDocument):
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
        self.check_mandatory_header()
        self.check_rate()
        self.check_period_open()

    def check_mandatory_header(self):
        for fieldname, label in MANDATORY:
            if not self.get(fieldname):
                frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)

    def check_rate(self):
        """А1: a foreign currency needs a rate on or before the document date."""
        from hivefirm.company.settings import get_setting
        from hivefirm.money.doctype.cash_payment.cash_payment_form import get_rate

        if not (self.get("currency") and get_setting("accounting_currency")):
            return
        day = self.get("posting_date") or frappe.utils.today()
        if not get_rate(self.currency, day):
            frappe.throw(f"Не задано курс валюти {self.currency} на {frappe.utils.getdate(day).strftime('%d.%m.%Y')}")

    def check_period_open(self):
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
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
        return {ACQUIRING_REGISTER: self.acquiring_movements()}

    def acquiring_movements(self) -> list[dict]:
        """«Розрахунки з еквайрерами»: one row from the header, always; receipt for a payment, expense for a refund.
        The commission is informative and does not change the balance; the balance is not controlled."""
        amount = round(float(self.get("document_amount") or 0), 2)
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
                "amount_currency": amount,
                "amount": round(amount * rate / multiplicity, 2),
                "commission_currency": round(amount * percent / 100, 2),
                "direction": "expense" if self.get("operation_kind") == "customer_refund" else "receipt",
                "line_no": 1,
            }
        ]
