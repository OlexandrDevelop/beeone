# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Payment Order document, «Платіжне доручення» (GRO-014): structure, numbering, rights.

Field behaviour, checks and states are added by GRO-200…GRO-211. The document is not submittable and makes no movements.
"""

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.money.platform import STATUS_MACHINES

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

# GRO-207: states, commands and the lock of the changes
DOCTYPE = "Payment Order"
STATE_TITLES = {"prepared": "Підготовлено", "sent": "Передано в банк", "paid": "Оплачено", "rejected": "Відхилено банком"}
MESSAGE_LOCKED = "Платіж передано в банк, зміна неможлива"
# fields that stay editable in place in the state «Передано в банк»; «Оплачено» is read-only
EDITABLE_SENT = ("comment", "order_state")
SYSTEM_FIELDS = ("order_state", "bank_payment")


def _title(state):
    return STATE_TITLES.get(state, state)


def _transitions() -> dict:
    return STATUS_MACHINES[DOCTYPE]["transitions"]


def transition_allowed(from_state, to_state) -> bool:
    return (from_state, to_state) in _transitions()


def commands(state) -> list:
    """Commands offered for an order in the state."""
    return list(STATUS_MACHINES[DOCTYPE]["commands"].get(state, []))


def _check_transition(old, new, manual=False):
    rule = _transitions().get((old, new))
    if rule is None or (manual and rule.get("system")):
        frappe.throw(f"Перехід зі стану „{_title(old)}“ у „{_title(new)}“ неможливий")


def _has_role(old, new, user=None):
    needed = set(_transitions()[(old, new)]["roles"])
    return not needed or bool((needed | {"System Manager"}) & set(frappe.get_roles(user or frappe.session.user)))


def _run_command(name, new_state):
    doc = frappe.get_doc(DOCTYPE, name)
    old = doc.order_state
    _check_transition(old, new_state, manual=True)
    if not _has_role(old, new_state):
        frappe.throw("Команда доступна лише ролям Бухгалтер-обліковець, Керівник")
    doc.flags.order_command = True
    doc.flags.ignore_permissions = True
    doc.order_state = new_state
    doc.save()
    return doc


@frappe.whitelist()
def send_to_bank(name):
    """«Передати в банк»: only changes the state and locks the amounts; the upload is done by the bank exchange."""
    return _run_command(name, "sent").order_state


@frappe.whitelist()
def return_order(name):
    """«Повернути»: from «Передано в банк» or «Відхилено банком» back to «Підготовлено»."""
    return _run_command(name, "prepared").order_state


@frappe.whitelist()
def get_commands(name):
    """Commands available to the current user for the order in its state."""
    state = frappe.db.get_value(DOCTYPE, name, "order_state")
    result = []
    for (source, target), rule in _transitions().items():
        if source == state and rule["command"] and _has_role(source, target):
            result.append(rule["command"])
    return result


REGISTER_FORMAT = "payment_order_register"
REGISTER_EMPTY = "Не вибрано жодного доручення"
REGISTER_ORGANIZATION = "Доручення різних організацій не можна друкувати одним реєстром"


@frappe.whitelist()
def register_data(names):
    """GRO-210: rows and totals of the register for the selected orders.

    Checks the read right of each order and the same organization; rows go by payment_date, priority (1 → 6), number;
    the totals are per currency.
    """
    if isinstance(names, str):
        names = frappe.parse_json(names) if names.strip().startswith("[") else [names]
    names = list(dict.fromkeys(names or []))
    if not names:
        frappe.throw(REGISTER_EMPTY)
    orders = []
    for name in names:
        doc = frappe.get_doc(DOCTYPE, name)
        doc.check_permission("read")
        orders.append(doc)
    organizations = {doc.organization for doc in orders}
    if len(organizations) > 1:
        frappe.throw(REGISTER_ORGANIZATION)
    organization = organizations.pop()
    org = frappe.db.get_value("Organization", organization, ["full_name", "title"], as_dict=True) or {}
    orders.sort(key=lambda d: (d.payment_date is None, str(d.payment_date or ""), int(d.payment_priority or 0), d.name))
    rows = []
    totals = {}
    for doc in orders:
        cp = frappe.db.get_value("Counterparty", doc.counterparty, ["counterparty_name", "full_name"], as_dict=True) or {}
        iban = frappe.db.get_value("Bank Account", doc.counterparty_bank_account, "iban") if doc.counterparty_bank_account else None
        amount = doc.document_amount or 0
        slot = totals.setdefault(doc.currency, {"currency": doc.currency, "count": 0, "amount": 0})
        slot["count"] += 1
        slot["amount"] += amount
        rows.append(
            {
                "name": doc.name,
                "date": doc.payment_date or doc.posting_date,
                "recipient": cp.get("full_name") or cp.get("counterparty_name") or doc.counterparty or "",
                "iban": iban or doc.counterparty_bank_account or "",
                "purpose": doc.payment_purpose or "",
                "priority": doc.payment_priority,
                "amount": amount,
                "currency": doc.currency,
            }
        )
    return {
        "organization": org.get("full_name") or org.get("title") or organization,
        "print_date": frappe.utils.today(),
        "rows": rows,
        "count": len(rows),
        "totals": list(totals.values()),
    }


@frappe.whitelist()
def payment_order_register(names):
    """«Друк реєстру»: the register of the selected orders; returns the data and the rendered HTML."""
    data = register_data(names)
    html = frappe.db.get_value("Print Format", REGISTER_FORMAT, "html") or ""
    data["html"] = frappe.render_template(html, {"frappe": frappe, "register": data})
    return data


LIST_FIELDS = (
    "name", "posting_date", "operation_kind", "organization", "bank_account", "counterparty",
    "document_amount", "currency", "order_state",
)
SKIP_NOT_PREPARED = "Доручення не в стані «Підготовлено»"


@frappe.whitelist()
def list_query(filters=None):
    """GRO-211: rows of the list (date, number, kind, payer, receiver, amount, state); the rights and the RLS by
    organizations are applied by frappe.get_list. Filters: period (from_date / to_date by posting_date), bank_account,
    order_state, plus any ordinary filter."""
    if isinstance(filters, str):
        filters = frappe.parse_json(filters) if filters.strip() else {}
    filters = dict(filters or {})
    conditions = []
    start, end = filters.pop("from_date", None), filters.pop("to_date", None)
    if start:
        conditions.append(["posting_date", ">=", start])
    if end:
        conditions.append(["posting_date", "<=", end])
    for key, value in filters.items():
        conditions.append([key, "in", value] if isinstance(value, (list, tuple)) else [key, "=", value])
    return frappe.get_list(
        DOCTYPE, filters=conditions, fields=list(LIST_FIELDS), order_by="posting_date desc, name desc", limit_page_length=0
    )


@frappe.whitelist()
def send_to_bank_bulk(names):
    """Bulk «Передати в банк»: sends the orders in «Підготовлено», the others are skipped and reported."""
    if isinstance(names, str):
        names = frappe.parse_json(names) if names.strip().startswith("[") else [names]
    sent, skipped = [], []
    for name in dict.fromkeys(names or []):
        state = frappe.db.get_value(DOCTYPE, name, "order_state")
        if state != "prepared":
            skipped.append({"name": name, "reason": SKIP_NOT_PREPARED})
            continue
        try:
            send_to_bank(name)
            sent.append(name)
        except Exception as exc:
            skipped.append({"name": name, "reason": str(exc)})
    return {"sent": sent, "skipped": skipped}


def set_state_system(name, state):
    """Called by the bank exchange and by the Bank Payment: bypasses the manual ban, the move must still be allowed."""
    doc = frappe.get_doc(DOCTYPE, name)
    _check_transition(doc.order_state, state)
    doc.flags.order_system = True
    doc.flags.system_state_change = True
    doc.flags.ignore_permissions = True
    doc.order_state = state
    doc.save()
    return doc


class PaymentOrder(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def _set_defaults(self):
        # an empty mandatory Select stays empty (and fails as mandatory) instead of taking its first option
        empty = [row for row in self.get("taxes") or [] if not row.get("charge_kind")]
        super()._set_defaults()
        for row in empty:
            row.charge_kind = None

    def validate(self):
        from beeone_app.payroll.writ_payments import validate_order

        validate_order(self)
        # the closed period is not checked: the document is not posted (docs, «Дата»)
        self.check_state()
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
        from beeone_app.core.localization import validate_iban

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
        from beeone_app.money.doctype.cash_payment.cash_payment_form import is_vat_payer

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

    # ------------------------------------------------------------ GRO-207: states and locks

    def check_state(self):
        if not self.get("order_state"):
            self.order_state = "prepared"
        system = self.flags.order_system
        if self.is_new():
            if self.order_state != "prepared" and not system:
                _check_transition("prepared", self.order_state, manual=True)
                if not _has_role("prepared", self.order_state):
                    frappe.throw(f"Перехід зі стану „{_title('prepared')}“ у „{_title(self.order_state)}“ неможливий")
            return
        before = self.get_doc_before_save()
        if before is None:
            return
        old, new = before.order_state, self.order_state
        if old != new and not system:
            _check_transition(old, new, manual=True)
            if not _has_role(old, new):
                frappe.throw("Команда доступна лише ролям Бухгалтер-обліковець, Керівник")
        if old in ("sent", "paid") and not (system or self.flags.order_command):
            self.check_locked(before, old)

    def check_locked(self, before, state):
        """In «Передано в банк» and «Оплачено» the amounts, rows, accounts and counterparty cannot be changed."""
        allowed = set(EDITABLE_SENT) if state == "sent" else set()
        skip = ("Section Break", "Column Break", "Tab Break", "HTML", "Button", "Heading")
        for df in self.meta.fields:
            if df.fieldtype in skip or df.fieldname in allowed:
                continue
            if df.fieldtype in ("Table", "Table MultiSelect"):
                if self._rows(self.get(df.fieldname)) != self._rows(before.get(df.fieldname)):
                    frappe.throw(MESSAGE_LOCKED)
            elif self.has_value_changed(df.fieldname):
                frappe.throw(MESSAGE_LOCKED)

    @staticmethod
    def _rows(rows):
        ignored = {"modified", "creation", "modified_by", "owner", "docstatus", "name"}
        return [{k: v for k, v in row.as_dict().items() if k not in ignored} for row in rows or []]
