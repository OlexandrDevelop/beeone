# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Bank Payment: behaviour of the header — creation, copy, date, kind, organization, bank account, currency, rate (GRO-160).

Source: docs/гроші/списання-з-рахунку.md (Поведінка полів › Шапка), docs/гроші/надходження-в-касу.md#алгоритми (А1, А2).
"""

import frappe

from hivefirm.core.forms import confirm, on_change, on_copy, on_create
from hivefirm.money.doctype.cash_payment.cash_payment_form import _recalculate_rows, get_rate

DOCTYPE = "Bank Payment"
TABLES = {"payment_details": ("supplier_payment", "customer_refund"), "taxes": ("tax_payment",)}

# operation kind -> predefined id of the Cash Flow Item
CASH_FLOW_ITEMS = {
    "supplier_payment": "supplier_payments",
    "customer_refund": "customer_receipts",
    "tax_payment": "taxes",
    "payroll": "payroll",
    "cash_withdrawal": "transfer",
    "currency_exchange": "currency_exchange",
    "loan_repayment": "loans",
    "other": "other_payments",
}

# fields that belong to some kinds only
KIND_FIELDS = {
    "counterparty": ("supplier_payment", "customer_refund", "loan_repayment"),
    "counterparty_bank_account": ("supplier_payment", "customer_refund", "loan_repayment"),
    "cash_box": ("cash_withdrawal",),
    "currency_deal_kind": ("currency_exchange",),
    "currency_account": ("currency_exchange",),
    "loan_contract": ("loan_repayment",),
    "interest_amount": ("loan_repayment",),
}

CONFIRM_DATE = "Перерахувати курси?"
CONFIRM_CLEAR = "Очистити несумісні поля й рядки?"
CONFIRM_ORGANIZATION = "Рахунок, касу й договори буде очищено"


def default_cash_flow_item(kind):
    """The predefined Cash Flow Item of the operation kind; None when it does not exist."""
    from hivefirm.money.data.cash_flow_items import get_predefined

    predefined_id = CASH_FLOW_ITEMS.get(kind or "")
    if not predefined_id:
        return None
    try:
        return get_predefined(predefined_id)
    except KeyError:
        pass
    from hivefirm.money.install import create_cash_flow_items

    create_cash_flow_items()
    try:
        return get_predefined(predefined_id)
    except KeyError:
        return None


def check_kind_allowed(doc):
    """The kinds «payroll» and «currency_exchange» need the functional options."""
    from hivefirm.company.settings import get_setting

    kind = doc.get("operation_kind")
    if kind == "payroll" and not get_setting("use_payroll"):
        frappe.throw("Вид «Виплата зарплати» недоступний: не ведеться облік зарплати")
    if kind == "currency_exchange" and not get_setting("use_multi_currency"):
        frappe.throw("Вид «Купівля або продаж валюти» недоступний: не ведеться облік у валютах")


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _apply_rate(doc):
    found = get_rate(doc.get("currency"), _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


def _rows(doc, table="payment_details"):
    return list(doc.get(table) or [])


def _has_amounts(doc):
    return float(doc.get("document_amount") or 0) > 0 or any(float(r.get("payment_amount") or 0) > 0 for r in _rows(doc))


def _user_organization():
    from hivefirm.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def main_bank_account(organization):
    """The user's own account when it is an open account of the organization, else the only open account."""
    if not organization:
        return None
    accounts = frappe.get_all(
        "Bank Account", filters={"owner": organization, "is_closed": 0, "deletion_mark": 0}, pluck="name"
    )
    own = frappe.db.get_value("User Default", {"user": frappe.session.user}, "bank_account")
    if own in accounts:
        return own
    return accounts[0] if len(accounts) == 1 else None


def _apply_account(doc):
    currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.get("bank_account") else None
    if currency:
        doc.currency = currency
    if doc.get("currency_account") and frappe.db.get_value("Bank Account", doc.currency_account, "currency") == doc.get("currency"):
        doc.currency_account = None
    _apply_rate(doc)
    _recalculate_rows(doc)


@on_create(DOCTYPE)
def on_create_bank_payment(doc):
    doc.operation_kind = "supplier_payment"
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.document_amount = 0
    doc.organization = _user_organization()
    doc.bank_account = main_bank_account(doc.organization)
    if doc.bank_account:
        doc.currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency")
    _apply_rate(doc)
    doc.cash_flow_item = default_cash_flow_item(doc.operation_kind)


@on_copy(DOCTYPE)
def on_copy_bank_payment(doc, source):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.statement_line = None
    doc.set("payment_order", None)  # a copy is not tied to the order of the original (GRO-161)
    _apply_rate(doc)
    _recalculate_rows(doc)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    if _has_amounts(doc):
        confirm(CONFIRM_DATE, key="recalculate_rates")
    _apply_rate(doc)
    _recalculate_rows(doc)


def _incompatible(doc, kind):
    fields = [
        name for name, kinds in KIND_FIELDS.items()
        if kind not in kinds and doc.get(name) and (name != "interest_amount" or float(doc.get(name)) != 0)
    ]
    tables = [name for name, kinds in TABLES.items() if kind not in kinds and _rows(doc, name)]
    return fields, tables


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    kind = doc.get("operation_kind")
    check_kind_allowed(doc)
    fields, tables = _incompatible(doc, kind)
    if fields or tables:
        confirm(CONFIRM_CLEAR, key="clear_incompatible")
        for name in fields:
            doc.set(name, 0 if name == "interest_amount" else None)
        for name in tables:
            doc.set(name, [])
    item = default_cash_flow_item(kind)
    if item:
        doc.cash_flow_item = item
    if kind == "currency_exchange" and not doc.get("currency_deal_kind"):
        doc.currency_deal_kind = "buy"
    if kind in TABLES["payment_details"]:
        doc.document_amount = sum(float(r.get("payment_amount") or 0) for r in _rows(doc))


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = doc.get("organization")
    foreign = [
        r for r in _rows(doc)
        if r.get("contract") and frappe.db.get_value("Counterparty Contract", r.contract, "organization") != organization
    ]
    if foreign or doc.get("loan_contract") or doc.get("cash_box"):
        confirm(CONFIRM_ORGANIZATION, key="clear_organization_fields")
    for r in foreign:
        r.contract = None
    doc.loan_contract = None
    doc.cash_box = None
    if not (doc.get("bank_account") and frappe.db.get_value("Bank Account", doc.bank_account, "owner") == organization):
        doc.bank_account = main_bank_account(organization)
    _apply_account(doc)


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account(doc, row=None):
    _apply_account(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    """The currency is read-only: it changes only through the bank account."""
    currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.get("bank_account") else None
    if currency:
        doc.currency = currency


def _on_change_rate(doc, row=None):
    from hivefirm.company.settings import get_setting

    if doc.get("currency") and doc.currency == get_setting("accounting_currency"):
        doc.exchange_rate, doc.exchange_multiplicity = 1.0, 1
    _recalculate_rows(doc, refresh_rate=False)


on_change(DOCTYPE, "exchange_rate")(_on_change_rate)
on_change(DOCTYPE, "exchange_multiplicity")(_on_change_rate)


# ---------------------------------------------------------------- GRO-161: counterparty, payment order, purpose

# operation kind -> flag of the counterparty (the creditor of a loan is a counterparty marked «Інше»)
COUNTERPARTY_FLAGS = {"supplier_payment": "is_supplier", "customer_refund": "is_customer", "loan_repayment": "is_other_party"}
CONTRACT_KINDS = {"supplier_payment": "with_supplier", "customer_refund": "with_customer"}
PURPOSE_PREFIX = "Оплата за"


def _single_contract(doc):
    kind = CONTRACT_KINDS.get(doc.get("operation_kind"))
    if not (doc.get("counterparty") and doc.get("organization") and kind):
        return None
    found = frappe.get_all(
        "Counterparty Contract",
        filters={"counterparty": doc.counterparty, "organization": doc.organization, "contract_kind": kind, "deletion_mark": 0},
        pluck="name",
        limit=2,
    )
    return found[0] if len(found) == 1 else None


def _open_accounts(counterparty):
    return frappe.get_all(
        "Bank Account",
        filters={"owner_type": "counterparty", "owner": counterparty, "is_closed": 0, "deletion_mark": 0},
        pluck="name",
    )


def _fill_counterparty_account(doc, contract=None):
    """The account of the contract, else the only open account of the counterparty."""
    account = None
    if contract and frappe.get_meta("Counterparty Contract").has_field("bank_account"):
        account = frappe.db.get_value("Counterparty Contract", contract, "bank_account")
    if not account:
        accounts = _open_accounts(doc.get("counterparty"))
        account = accounts[0] if len(accounts) == 1 else None
    if account:
        doc.counterparty_bank_account = account


def purpose_from_template(doc):
    """«Оплата за {документ}, у т.ч. ПДВ {сума}» from the first row with a document; else None."""
    rows = _rows(doc)
    for row in rows:
        document = row.get("invoice") or row.get("settlement_document") or row.get("order")
        if not document:
            continue
        label = row.get("invoice_type") or row.get("settlement_document_type") or row.get("order_type")
        text = f"{PURPOSE_PREFIX} {frappe._(label) if label else ''} {document}".replace("  ", " ")
        vat = sum(float(r.get("vat_amount") or 0) for r in rows)
        return f"{text}, у т.ч. ПДВ {vat:.2f}" if vat > 0 else text
    return None


def _fill_purpose(doc):
    """Fills an empty purpose: the template, then the default purpose of the account."""
    if doc.get("payment_purpose"):
        return
    purpose = purpose_from_template(doc)
    if not purpose and doc.get("bank_account"):
        purpose = frappe.db.get_value("Bank Account", doc.bank_account, "payment_purpose_default")
    if purpose:
        doc.payment_purpose = purpose[:250]


def _fill_from_payment_order(doc):
    order = doc.get("payment_order")
    if not order:
        return
    values = frappe.db.get_value(
        "Payment Order", order, ["posting_date", "counterparty", "counterparty_bank_account", "payment_purpose"], as_dict=True
    )
    if not values:
        return
    digits = "".join(c for c in order if c.isdigit()).lstrip("0")
    doc.bank_document_number = (digits if digits and not order.isdigit() else order)[:20]
    doc.bank_document_date = values.posting_date
    if values.counterparty_bank_account:
        doc.counterparty_bank_account = values.counterparty_bank_account
    if not doc.get("counterparty") and values.counterparty:
        doc.counterparty = values.counterparty
    if not doc.get("payment_purpose") and values.payment_purpose:
        doc.payment_purpose = values.payment_purpose[:250]


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    for detail in _rows(doc):
        detail.contract = None
    if not doc.get("counterparty"):
        return
    contract = _single_contract(doc)
    if contract:
        for detail in _rows(doc):
            detail.contract = contract
    if doc.get("counterparty_bank_account") and frappe.db.get_value(
        "Bank Account", doc.counterparty_bank_account, "owner"
    ) != doc.counterparty:
        doc.counterparty_bank_account = None
    _fill_counterparty_account(doc, contract)
    _fill_purpose(doc)


@on_change(DOCTYPE, "payment_order")
def on_change_payment_order(doc, row=None):
    _fill_from_payment_order(doc)


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account_purpose(doc, row=None):
    _fill_purpose(doc)


def payment_order_mismatch(doc):
    """The warning text when the amount or the counterparty differs from the payment order; None when they agree."""
    if not doc.get("payment_order"):
        return None
    order = frappe.db.get_value("Payment Order", doc.payment_order, ["document_amount", "counterparty"], as_dict=True)
    if not order:
        return None
    if abs(float(order.document_amount or 0) - float(doc.get("document_amount") or 0)) > 0.005:
        return f"Сума списання не збігається із сумою платіжного доручення {doc.payment_order}"
    if order.counterparty and doc.get("counterparty") and order.counterparty != doc.counterparty:
        return f"Контрагент не збігається з контрагентом платіжного доручення {doc.payment_order}"
    return None


def check_counterparty_fields(doc):
    """Server checks of GRO-161: counterparty, its account, payment order, payment document, purpose, statement line."""
    kind = doc.get("operation_kind")
    if kind not in KIND_FIELDS["counterparty"]:
        doc.counterparty = None
        doc.counterparty_bank_account = None
    elif not doc.get("counterparty"):
        frappe.throw("Не заповнено поле „Контрагент“", frappe.MandatoryError)
    if doc.get("counterparty"):
        flag = COUNTERPARTY_FLAGS[kind]
        values = frappe.db.get_value("Counterparty", doc.counterparty, ["is_group", flag], as_dict=True)
        if values:
            if values.is_group:
                frappe.throw(f"„{doc.counterparty}“ — група, вибрати можна лише елемент")
            if not values.get(flag):
                sign = {"is_supplier": "Постачальник", "is_customer": "Покупець", "is_other_party": "Інше"}[flag]
                frappe.throw(f"Контрагент „{doc.counterparty}“ не має ознаки „{sign}“")
    if doc.get("counterparty_bank_account"):
        account = frappe.db.get_value(
            "Bank Account", doc.counterparty_bank_account, ["owner", "owner_type", "is_closed"], as_dict=True
        )
        if account:
            if account.owner_type != "counterparty" or account.owner != doc.get("counterparty"):
                frappe.throw("Рахунок не належить контрагенту")
            if account.is_closed and (doc.is_new() or doc.has_value_changed("counterparty_bank_account")):
                frappe.throw("Рахунок контрагента закрито")
    _check_payment_order(doc)
    _check_bank_document_date(doc)
    if not (doc.get("payment_purpose") or "").strip():
        frappe.throw("Не заповнено поле „Призначення платежу“", frappe.MandatoryError)
    _check_statement_line(doc)


def _check_payment_order(doc):
    if not doc.is_new():
        before = doc.get_doc_before_save()
        if before is not None and before.get("payment_order") != doc.get("payment_order"):
            doc.payment_order = before.get("payment_order")  # not changed by hand
    order = doc.get("payment_order")
    if not order:
        return
    values = frappe.db.get_value("Payment Order", order, ["organization", "bank_account"], as_dict=True)
    if values and (values.organization != doc.get("organization") or values.bank_account != doc.get("bank_account")):
        frappe.throw(f"Платіжне доручення {order} належить іншій організації або рахунку")
    if frappe.db.exists("Bank Payment", {"payment_order": order, "name": ("!=", doc.name), "docstatus": ("<", 2)}):
        frappe.throw(f"Платіжне доручення {order} вже використано")
    warning = payment_order_mismatch(doc)
    if warning:
        frappe.msgprint(warning, indicator="orange")


def _check_bank_document_date(doc):
    date = doc.get("bank_document_date")
    if date and str(date)[:10] > _date(doc):
        frappe.throw("Дата платіжного документа не може бути пізніше дати списання")


def _check_statement_line(doc):
    line = doc.get("statement_line")
    if not line:
        return
    for doctype in ("Bank Payment", "Bank Receipt"):
        if not frappe.get_meta(doctype).has_field("statement_line"):
            continue
        used = frappe.db.get_value(
            doctype, {"statement_line": line, "name": ("!=", doc.name), "docstatus": ("<", 2)}, "name"
        )
        if used:
            frappe.throw(f"Рядок виписки вже використано документом {used}")
