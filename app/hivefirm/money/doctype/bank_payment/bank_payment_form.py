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
    doc.set("payment_order", None)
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
