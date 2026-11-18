# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Request: behaviour of the header — creation, copy, date, organization, requester, payment form,
cash box / bank account, currency, rate (GRO-230).

Source: docs/гроші/заявка-на-витрачання-коштів.md (Поведінка полів › Шапка), docs/гроші/надходження-в-касу.md#алгоритми (А1).
"""

import frappe

from hivefirm.core.forms import on_change, on_copy, on_create
from hivefirm.money.doctype.cash_payment.cash_payment_form import get_rate, main_bank_account, main_cash_box

DOCTYPE = "Payment Request"


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _apply_rate(doc):
    found = get_rate(doc.get("currency"), _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


def _user_organization():
    from hivefirm.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _user_employee():
    return frappe.db.get_value("Employee", {"user": frappe.session.user, "deletion_mark": 0}, "name")


def _source_currency(doc):
    """The currency of the chosen cash box or bank account; None when there is no source."""
    if doc.get("cash_kind") == "cash" and doc.get("cash_box"):
        return frappe.db.get_value("Cash Box", doc.cash_box, "currency")
    if doc.get("cash_kind") == "bank" and doc.get("bank_account"):
        return frappe.db.get_value("Bank Account", doc.bank_account, "currency")
    return None


def _fill_source(doc):
    """The main cash box (cash) or the main bank account (bank) of the organization, and its currency."""
    if doc.get("cash_kind") == "cash":
        doc.cash_box = main_cash_box(doc.get("organization"))
    else:
        doc.bank_account = main_bank_account(doc.get("organization"))
    _apply_source_currency(doc)


def _apply_source_currency(doc):
    currency = _source_currency(doc)
    if currency:
        doc.currency = currency
    _apply_rate(doc)


@on_create(DOCTYPE)
def on_create_payment_request(doc):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_organization()
    doc.requester = _user_employee()
    doc.cash_kind = "bank"
    doc.approval_state = "draft"
    doc.paid_amount = 0
    doc.payment_date = doc.posting_date
    _fill_source(doc)


@on_copy(DOCTYPE)
def on_copy_payment_request(doc, source):
    doc.approval_state = "draft"
    doc.approved_by = None
    doc.approved_at = None
    doc.rejection_reason = None
    doc.paid_amount = 0
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    _apply_rate(doc)


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    _apply_rate(doc)
    if doc.get("posting_date") and (not doc.get("payment_date") or str(doc.payment_date)[:10] < _date(doc)):
        doc.payment_date = doc.posting_date


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    doc.contract = None
    doc.cash_box = None
    doc.bank_account = None


@on_change(DOCTYPE, "cash_kind")
def on_change_cash_kind(doc, row=None):
    doc.cash_box = None
    doc.bank_account = None
    _fill_source(doc)


@on_change(DOCTYPE, "cash_box")
def on_change_cash_box(doc, row=None):
    _apply_source_currency(doc)


@on_change(DOCTYPE, "bank_account")
def on_change_bank_account(doc, row=None):
    _apply_source_currency(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    _apply_rate(doc)


# exchange_rate / exchange_multiplicity: a manual change starts no other handler (no handlers registered)
