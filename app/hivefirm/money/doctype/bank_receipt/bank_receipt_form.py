# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Bank Receipt: behaviour of the header — creation, copy, date, kind, organization, bank account, currency, rate (GRO-140).

Source: docs/гроші/надходження-на-рахунок.md (Поведінка полів › Шапка), docs/гроші/надходження-в-касу.md#алгоритми (А1, А2, А4).
The algorithms А1, А2 are the shared ones of the money documents (cash_payment_form: get_rate, _recalculate_rows).
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import confirm, on_change, on_copy, on_create
from hivefirm.money.doctype.cash_payment.cash_payment_form import (
    _recalculate_rows,
    _user_organization,
    get_rate,
    main_bank_account,
    main_business_line,
)

DOCTYPE = "Bank Receipt"
TABLES = {"payment_details": ("customer_payment", "supplier_refund"), "acquiring_details": ("from_acquirer",)}

# А4: operation kind -> (constant of HiveFirm Settings or None, predefined id of the Cash Flow Item)
CASH_FLOW_ITEMS = {
    "customer_payment": ("cash_flow_item_customer_receipts", "customer_receipts"),
    "supplier_refund": (None, "supplier_payments"),
    "from_acquirer": (None, "acquiring"),
    "collection": (None, "transfer"),
    "loan_received": (None, "loans"),
    "currency_sale": (None, "currency_exchange"),
    "other": (None, "other_receipts"),
}

# fields that belong to some kinds only
KIND_FIELDS = {
    "counterparty": ("customer_payment", "supplier_refund", "loan_received"),
    "counterparty_bank_account": ("customer_payment", "supplier_refund", "loan_received"),
    "acquiring_terminal": ("from_acquirer",),
    "cash_box": ("collection",),
    "currency_account": ("currency_sale",),
    "currency_amount": ("currency_sale",),
    "loan_contract": ("loan_received",),
    "income_expense_item": ("other",),
}

# the kinds that need a functional option
KIND_OPTIONS = {"from_acquirer": "use_acquiring", "currency_sale": "use_multi_currency"}
KIND_OPTION_TITLES = {
    "from_acquirer": "Вид «Від еквайрера» недоступний: не ведеться облік еквайрингу",
    "currency_sale": "Вид «Продаж валюти» недоступний: не ведеться облік у валютах",
}

CONFIRM_DATE = "Перерахувати курси за новою датою?"
CONFIRM_CLEAR = "Очистити несумісні поля й рядки?"
CONFIRM_ORGANIZATION = "Рахунок, касу й договори буде очищено"


def default_cash_flow_item(kind):
    """А4: the Cash Flow Item of the operation kind; None when it does not exist."""
    from hivefirm.company.settings import get_setting
    from hivefirm.money.data.cash_flow_items import get_predefined

    constant, predefined_id = CASH_FLOW_ITEMS.get(kind or "", (None, None))
    if not predefined_id:
        return None
    if constant and frappe.get_meta("HiveFirm Settings").has_field(constant):
        value = get_setting(constant)
        if value:
            return value
    try:
        return get_predefined(predefined_id)
    except KeyError:
        pass
    # the predefined items are missing (a site installed without them): create them once, idempotently
    from hivefirm.money.install import create_cash_flow_items

    create_cash_flow_items()
    try:
        return get_predefined(predefined_id)
    except KeyError:
        return None


def kind_allowed(kind):
    from hivefirm.company.settings import get_setting

    option = KIND_OPTIONS.get(kind)
    return not option or bool(get_setting(option))


def check_kind_allowed(doc):
    kind = doc.get("operation_kind")
    if not kind_allowed(kind):
        frappe.throw(KIND_OPTION_TITLES[kind])


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _rate_from_statement(doc):
    """Decision of the document: the rate of «currency_sale» comes from the bank statement and is kept."""
    return doc.get("operation_kind") == "currency_sale" and doc.get("statement_line") and float(doc.get("exchange_rate") or 0) > 0


def _apply_rate(doc):
    """А1: the rate of the currency on the document date (the NBU rate); a missing rate is reported at save."""
    if _rate_from_statement(doc):
        return
    found = get_rate(doc.get("currency"), _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


def _rows(doc, table="payment_details"):
    return list(doc.get(table) or [])


def _has_amounts(doc):
    return float(doc.get("document_amount") or 0) > 0 or any(float(r.get("payment_amount") or 0) > 0 for r in _rows(doc))


def _apply_account(doc):
    currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.get("bank_account") else None
    if currency:
        doc.currency = currency
    if doc.get("currency_account") and frappe.db.get_value("Bank Account", doc.currency_account, "currency") == doc.get("currency"):
        doc.currency_account = None
    _apply_rate(doc)
    _recalculate_rows(doc)


@on_create(DOCTYPE)
def on_create_bank_receipt(doc):
    doc.operation_kind = "customer_payment"
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.document_amount = 0
    doc.organization = _user_organization()
    doc.bank_account = main_bank_account(doc.organization)
    if doc.bank_account:
        doc.currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency")
    doc.exchange_rate, doc.exchange_multiplicity = 1.0, 1
    _apply_rate(doc)
    doc.cash_flow_item = default_cash_flow_item(doc.operation_kind)
    doc.business_line = main_business_line()


@on_copy(DOCTYPE)
def on_copy_bank_receipt(doc, source):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.statement_line = None
    doc.bank_document_number = None
    doc.bank_document_date = None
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
        if kind not in kinds and doc.get(name) and (name != "currency_amount" or float(doc.get(name)) != 0)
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
            doc.set(name, 0 if name == "currency_amount" else None)
        for name in tables:
            doc.set(name, [])
    item = default_cash_flow_item(kind)
    if item:
        doc.cash_flow_item = item
    # the rate of «currency_sale» is the bank rate: it is not overwritten here, the other kinds keep the NBU rate
    if kind != "currency_sale" and not doc.get("exchange_rate"):
        _apply_rate(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = doc.get("organization")
    foreign = [
        r for r in _rows(doc)
        if r.get("contract") and frappe.db.get_value("Counterparty Contract", r.contract, "organization") != organization
    ]
    foreign_loan = doc.get("loan_contract") and frappe.db.get_value(
        "Counterparty Contract", doc.loan_contract, "organization"
    ) != organization
    if foreign or foreign_loan or doc.get("cash_box") or doc.get("acquiring_terminal") or doc.get("currency_account"):
        confirm(CONFIRM_ORGANIZATION, key="clear_organization_fields")
    for r in foreign:
        r.contract = None
    if foreign_loan:
        doc.loan_contract = None
    for name, doctype, owner_field in (
        ("cash_box", "Cash Box", "organization"),
        ("acquiring_terminal", "Acquiring Terminal", "organization"),
        ("currency_account", "Bank Account", "owner"),
    ):
        value = doc.get(name)
        if value and frappe.db.get_value(doctype, value, owner_field) != organization:
            doc.set(name, None)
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


# ---------------------------------------------------------------- choices
#
# The filters of the form; at save the platform applies them with the name of the value, so while a document is being
# saved (_action is set by Frappe only in save/submit) they answer «no restriction» and the messages are thrown by the
# checks of the document (GRO-146).


def _choice(fieldname):
    def decorator(fn):
        def wrapper(doc, row=None):
            return {} if getattr(doc, "_action", None) else fn(doc, row)

        wrapper.__name__ = fn.__name__
        choice(DOCTYPE, fieldname)(wrapper)
        return fn

    return decorator


@_choice("operation_kind")
def operation_kind_choice(doc, row=None):
    allowed = [k for k in CASH_FLOW_ITEMS if kind_allowed(k)]
    return {"name": ["in", allowed]}


@_choice("bank_account")
def bank_account_choice(doc, row=None):
    """The open accounts of the organization; an account closed by now is closed on the document date too."""
    return {"owner": doc.get("organization") or "", "is_closed": 0, "deletion_mark": 0}


@_choice("currency")
def currency_choice(doc, row=None):
    currency = frappe.db.get_value("Bank Account", doc.get("bank_account"), "currency") if doc.get("bank_account") else None
    return {"name": currency} if currency else {}
