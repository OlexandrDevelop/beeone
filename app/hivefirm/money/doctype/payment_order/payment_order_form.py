# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Order: behaviour of the header — number, date, kind, organization, payer account, currency (GRO-200).

Source: docs/гроші/платіжне-доручення.md (Поведінка полів › Шапка), docs/гроші/списання-з-рахунку.md (the same rules).
The document is not posted, so the closed period is not checked.
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import confirm, on_change, on_copy, on_create, totals
from hivefirm.money.doctype.bank_payment.bank_payment_form import (
    _user_organization,
    default_cash_flow_item,
    main_bank_account,
)

DOCTYPE = "Payment Order"
STATE_PREPARED = "prepared"
TABLES = {"payment_details": ("supplier_payment", "customer_refund"), "taxes": ("tax_payment",)}

# fields that belong to some kinds only
KIND_FIELDS = {"loan_contract": ("loan_repayment",)}

DEFAULT_PRIORITY = "5"
TAX_PRIORITY = "3"

CONFIRM_CLEAR = "Очистити несумісні поля й рядки?"
MESSAGE_ORGANIZATION = "Немає доступу до організації"


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _rows(doc, table="payment_details"):
    return list(doc.get(table) or [])


def _account_values(account):
    if not account:
        return None
    return frappe.db.get_value("Bank Account", account, ["owner", "currency", "is_closed"], as_dict=True)


def check_kind_allowed(doc):
    """The kind «payroll» needs the functional option «use_payroll»."""
    from hivefirm.company.settings import get_setting

    if doc.get("operation_kind") == "payroll" and not get_setting("use_payroll"):
        frappe.throw("Вид «Виплата зарплати» недоступний: не ведеться облік зарплати")


def _apply_account(doc):
    """The currency of the document is the currency of the payer account; a recipient account in another one is cleared."""
    values = _account_values(doc.get("bank_account"))
    if values and values.currency:
        doc.currency = values.currency
    if doc.get("counterparty_bank_account") and doc.get("currency"):
        if frappe.db.get_value("Bank Account", doc.counterparty_bank_account, "currency") != doc.currency:
            doc.counterparty_bank_account = None


@on_create(DOCTYPE)
def on_create_payment_order(doc):
    doc.posting_date = frappe.utils.today()
    doc.operation_kind = "supplier_payment"
    doc.organization = _user_organization()
    doc.bank_account = main_bank_account(doc.organization)
    if doc.bank_account:
        doc.currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency")
    doc.order_state = STATE_PREPARED
    doc.payment_priority = DEFAULT_PRIORITY
    doc.payment_date = doc.posting_date
    doc.cash_flow_item = default_cash_flow_item(doc.operation_kind)


@on_copy(DOCTYPE)
def on_copy_payment_order(doc, source):
    # the kind stays as in the original; the new number is given at save by the numbering
    doc.posting_date = frappe.utils.today()
    doc.order_state = STATE_PREPARED


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    date = _date(doc)
    if doc.get("payment_date") and str(doc.payment_date)[:10] < date:
        doc.payment_date = date


def _incompatible(doc, kind):
    fields = [name for name, kinds in KIND_FIELDS.items() if kind not in kinds and doc.get(name)]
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
            doc.set(name, None)
        for name in tables:
            doc.set(name, [])
    item = default_cash_flow_item(kind)
    if item:
        doc.cash_flow_item = item
    doc.payment_priority = TAX_PRIORITY if kind == "tax_payment" else DEFAULT_PRIORITY


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    doc.counterparty_bank_account = None
    for detail in _rows(doc):
        detail.contract = None
    doc.bank_account = main_bank_account(doc.get("organization"))
    _apply_account(doc)


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account(doc, row=None):
    _apply_account(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    """The currency is read-only: it changes only through the payer account."""
    values = _account_values(doc.get("bank_account"))
    if values and values.currency:
        doc.currency = values.currency


# ---------------------------------------------------------------- server checks
#
# The document class is outside this task, so the checks run as the @totals handler of the platform validate.


def check_header(doc):
    """The payer account is an open account of the organization; the currency is its currency; the date and the kind
    are changed only in the state «Підготовлено»."""
    check_kind_allowed(doc)
    if not doc.get("posting_date"):
        frappe.throw("Не заповнено поле „Дата“")
    values = _account_values(doc.get("bank_account"))
    if values:
        if doc.get("organization") and values.owner != doc.organization:
            frappe.throw("Рахунок не належить організації")
        if values.is_closed and (doc.is_new() or doc.has_value_changed("bank_account")):
            frappe.throw("Рахунок закрито")
        if values.currency:
            doc.currency = values.currency  # read-only: a direct change is ignored
    before = None if doc.is_new() else doc.get_doc_before_save()
    if before is not None and before.get("order_state") != STATE_PREPARED:
        if str(before.get("posting_date") or "")[:10] != str(doc.get("posting_date") or "")[:10]:
            frappe.throw("Дату можна змінювати лише в стані „Підготовлено“")
        if before.get("operation_kind") != doc.get("operation_kind"):
            frappe.throw("Вид операції можна змінювати лише в стані „Підготовлено“")


@totals(DOCTYPE)
def validate_payment_order_header(doc):
    check_header(doc)


# ---------------------------------------------------------------- choices
#
# The filters of the form; while a document is being saved they answer «no restriction» and the messages are thrown by
# the checks above.


def _choice(fieldname, **kwargs):
    def decorator(fn):
        def wrapper(doc, row=None):
            return {} if getattr(doc, "_action", None) else fn(doc, row)

        wrapper.__name__ = fn.__name__
        choice(DOCTYPE, fieldname, **kwargs)(wrapper)
        return fn

    return decorator


@_choice("organization", message=MESSAGE_ORGANIZATION)
def organization_choice(doc, row=None):
    from hivefirm.money.doctype.cash_payment.cash_payment_form import _restricted

    return _restricted("Organization", {})


@_choice("bank_account")
def bank_account_choice(doc, row=None):
    return {"owner": doc.get("organization") or "", "is_closed": 0, "deletion_mark": 0}


@_choice("currency")
def currency_choice(doc, row=None):
    values = _account_values(doc.get("bank_account"))
    return {"name": values.currency} if values and values.currency else {}
