# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Payment Request document, «Заявка на витрачання коштів» (GRO-017): structure, numbering, rights.

Field behaviour, checks, states, movements and «paid» are added by GRO-230…GRO-240.
GRO-233: checks of the save and the posting (mandatory fields, amount, payment date, rate, closed period, contract, number).
GRO-234: states, commands of the approval, rejection reason, field locks, rights (the machine is in money/platform.py).
"""

import frappe
from frappe.beeone import numbering as platform_numbering
from frappe.beeone.registers import posting

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for
from beeone_app.money.platform import STATUS_MACHINES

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

# GRO-234
DOCTYPE = "Payment Request"
STATE_TITLES = {
    "draft": "Чернетка",
    "pending": "На погодженні",
    "approved": "Погоджено",
    "rejected": "Відхилено",
    "paid": "Оплачено",
}
MESSAGE_ONLY_HEAD = "Погодити може лише Керівник"
MESSAGE_REASON = "Вкажіть причину відхилення"
MESSAGE_PAYMENTS = "За заявкою є оплати, скасування неможливе"
MESSAGE_MARKED = "Документ позначено на видалення"
MESSAGE_POSTED = "Спочатку скасуйте проведення"
# the fields that change by the commands only; the rest are the data of the document and are locked outside the draft
STATE_FIELDS = ("approval_state", "approved_by", "approved_at", "rejection_reason", "paid_amount")
# fields still editable in place while the request is approved and not paid (GRO-235)
EDITABLE_APPROVED = ("document_amount", "payment_date", "payment_purpose", "comment")
NO_VALUE_TYPES = frozenset(
    ("Section Break", "Column Break", "Tab Break", "HTML", "Button", "Heading", "Table", "Table MultiSelect")
)


def _title(state):
    return STATE_TITLES.get(state, state)


def _transitions() -> dict:
    return STATUS_MACHINES[DOCTYPE]["transitions"]


def transition_allowed(from_state, to_state) -> bool:
    return (from_state, to_state) in _transitions()


def commands(state) -> list:
    """Commands offered for a request in the state."""
    return list(STATUS_MACHINES[DOCTYPE]["commands"].get(state, []))


def _check_transition(old, new):
    if not transition_allowed(old, new):
        frappe.throw(f"Перехід зі стану „{_title(old)}“ у „{_title(new)}“ неможливий")


def _check_roles(old, new, user=None):
    roles = set(frappe.get_roles(user or frappe.session.user))
    needed = set(_transitions()[(old, new)]["roles"])
    if needed and not needed & roles:
        frappe.throw(MESSAGE_ONLY_HEAD if "Керівник" in needed else f"Команда доступна лише ролі {', '.join(sorted(needed))}")


def _run_command(name, new_state, reason=None):
    """Move the request by a command: check the transition and the role, then apply the effect."""
    doc = frappe.get_doc(DOCTYPE, name)
    old = doc.approval_state
    _check_transition(old, new_state)
    _check_roles(old, new_state)
    doc.flags.approval_command = True
    doc.flags.ignore_permissions = True
    if new_state == "approved":
        if doc.get("deletion_mark"):
            frappe.throw(MESSAGE_MARKED)
        doc.approval_state = new_state
        doc.approved_by = frappe.session.user
        doc.approved_at = frappe.utils.now_datetime()
        doc.submit()
    elif new_state == "rejected":
        if not (reason or "").strip():
            frappe.throw(MESSAGE_REASON)
        doc.approval_state = new_state
        doc.rejection_reason = reason.strip()
        doc.save()
    elif old == "approved":  # unapprove: unpost and return to the draft
        doc.unapprove()
    else:  # submit for approval, return the rejected one to the draft
        doc.approval_state = new_state
        if old == "rejected":
            doc.rejection_reason = None
        doc.save()
    return doc


@frappe.whitelist()
def submit_for_approval(name):
    return _run_command(name, "pending").approval_state


@frappe.whitelist()
def approve(name):
    return _run_command(name, "approved").approval_state


@frappe.whitelist()
def reject(name, reason=None):
    return _run_command(name, "rejected", reason).approval_state


@frappe.whitelist()
def unapprove(name):
    return _run_command(name, "draft").approval_state


@frappe.whitelist()
def return_to_draft(name):
    return _run_command(name, "draft").approval_state


@frappe.whitelist()
def get_commands(name):
    """Commands available to the current user for the request in its state."""
    state = frappe.db.get_value(DOCTYPE, name, "approval_state")
    roles = set(frappe.get_roles())
    result = []
    for (source, _target), rule in _transitions().items():
        if source == state and rule["command"] and (not rule["roles"] or set(rule["roles"]) & roles):
            result.append(rule["command"])
    return result


def set_state_system(name, new_state):
    """The system move «Погоджено» ⇄ «Оплачено» (GRO-236): only the transitions marked `system`."""
    old = frappe.db.get_value(DOCTYPE, name, "approval_state")
    if old == new_state:
        return
    if not _transitions().get((old, new_state), {}).get("system"):
        _check_transition(old, new_state)
    frappe.db.set_value(DOCTYPE, name, "approval_state", new_state)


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

    def check_permission(self, permtype="write", *args, **kwargs):
        """A posted document is not deleted; the platform text is replaced with the HiveFirm one."""
        if permtype == "delete" and self.docstatus == 1:
            frappe.throw(MESSAGE_POSTED)
        return super().check_permission(permtype, *args, **kwargs)

    def on_trash(self):
        if self.docstatus == 1:
            frappe.throw(MESSAGE_POSTED)

    # ------------------------------------------------------------ GRO-234: states, locks, commands

    def check_state(self):
        before = None if self.is_new() else self.get_doc_before_save()
        if not self.get("approval_state"):
            self.approval_state = "draft"
        if before is None:
            if self.approval_state != "draft":
                _check_transition("draft", self.approval_state)
            return
        old, new = before.approval_state, self.approval_state
        if old != new and not (self.flags.approval_command or self.flags.approval_system):
            _check_transition(old, new)  # a manual change of an allowed move is refused too: commands only
            frappe.throw(f"Перехід зі стану „{_title(old)}“ у „{_title(new)}“ неможливий")
        if old != new and self.flags.approval_system and not _transitions().get((old, new), {}).get("system"):
            _check_transition(old, new)
        if not self.flags.approval_command and not self.flags.approval_system:
            for fieldname in ("approved_by", "approved_at", "rejection_reason"):
                if self.has_value_changed(fieldname):
                    frappe.throw(f"Поле „{self.meta.get_label(fieldname)}“ змінюється лише командами")
        if new == "rejected" and not (self.get("rejection_reason") or "").strip():
            frappe.throw(MESSAGE_REASON)
        self.check_locked_fields(old)

    def check_locked_fields(self, state):
        """Outside the draft the data fields are locked; an approved request keeps a few editable in place."""
        if state == "draft" or self.flags.approval_command or self.flags.approval_system:
            return
        allowed = set(STATE_FIELDS)
        if state == "approved":
            allowed |= set(EDITABLE_APPROVED)
        for df in self.meta.fields:
            if df.fieldtype in NO_VALUE_TYPES or df.fieldname in allowed:
                continue
            if self.has_value_changed(df.fieldname):
                frappe.throw(f"Поле „{df.label or df.fieldname}“ заблоковане в стані „{_title(state)}“")

    def unapprove(self):
        """«Скасувати погодження»: remove the movements and return the document to the draft."""
        if frappe.utils.flt(self.get("paid_amount")) > 0:
            frappe.throw(MESSAGE_PAYMENTS)
        self.check_period_open()
        self.unpost_movements()
        values = {"docstatus": 0, "approval_state": "draft", "approved_by": None, "approved_at": None}
        self.db_set(values, update_modified=True)
        self.reload()

    # ------------------------------------------------------------ GRO-233: checks of the save and the posting

    def validate(self):
        self.check_state()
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

    # ------------------------------------------------------------ GRO-235: the payment calendar

    def make_movements(self):
        """One planned payment (receipt of the plan, direction «payment») dated by `payment_date` (A2); no balance control.

        Written in «approved» and «paid» (the plan stays for the history); in the other states there are no movements.
        An edit in place (POSTED_EDITABLE) and a repost rewrite the row.
        """
        if self.get("approval_state") not in PLANNED_STATES:
            return {}
        amount = round(frappe.utils.flt(self.get("document_amount")), 2)
        rate = frappe.utils.flt(self.get("exchange_rate")) or 1
        multiplicity = frappe.utils.cint(self.get("exchange_multiplicity")) or 1
        return {
            "Payment Calendar": [
                {
                    "payment_date": self.payment_date,
                    "organization": self.organization,
                    "direction": "payment",
                    "cash_flow_item": self.get("cash_flow_item"),
                    "counterparty": self.get("counterparty"),
                    "contract": self.get("contract"),
                    "planning_document_type": self.doctype,
                    "planning_document": self.name,
                    "currency": self.currency,
                    "amount_currency": amount,
                    "amount": round(amount * rate / multiplicity, 2),
                    "movement": "receipt",
                }
            ]
        }


PLANNED_STATES = ("approved", "paid")
MOVEMENT_REGISTERS = ["Payment Calendar"]


def ensure_movement_registers():
    """GRO-235: declare the register the request writes (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    if meta.movement_registers(DOCTYPE) == MOVEMENT_REGISTERS or not frappe.db.exists("Register", "Payment Calendar"):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, MOVEMENT_REGISTERS)


def on_doctype_update():
    ensure_movement_registers()
