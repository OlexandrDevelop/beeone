# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cash Payment: behaviour of the header — creation, copy, date, kind, organization, cash box, currency, rate (GRO-120).

Source: docs/гроші/видаток-з-каси.md (Поведінка полів › Шапка; алгоритми А1, А2, А4).
"""

import frappe

from hivefirm.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Cash Payment"
TABLE = "payment_details"
TABLE_KINDS = ("supplier_payment", "customer_refund")

# А4: operation kind -> (constant of HiveFirm Settings or None, predefined id of the Cash Flow Item)
CASH_FLOW_ITEMS = {
    "supplier_payment": ("cash_flow_item_supplier_payments", "supplier_payments"),
    "customer_refund": ("cash_flow_item_customer_receipts", "customer_receipts"),
    "payroll": (None, "payroll"),
    "advance_issue": (None, "advance_holder_issue"),
    "to_bank": (None, "transfer"),
    "other": (None, "other_payments"),
}

# fields that belong to one kind only
KIND_FIELDS = {
    "counterparty": TABLE_KINDS,
    "advance_holder": ("advance_issue",),
    "payroll_sheet": ("payroll",),
    "bank_account": ("to_bank",),
    "income_expense_item": ("other",),
    "business_line": ("other",),
    "charge_kind": ("other",),
    "tax_period": ("other",),
}

CONFIRM_DATE = "Перерахувати курси?"
CONFIRM_DETAILS = "Розшифровка платежу буде очищена"
CONFIRM_CURRENCY = "Валюта каси інша; суми буде перераховано"
CONFIRM_CONTRACTS = "Договори іншої організації буде очищено"


# ---------------------------------------------------------------- А4


def default_cash_flow_item(kind):
    """А4: the Cash Flow Item of the operation kind; None when the item does not exist yet."""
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


# ---------------------------------------------------------------- А1


def get_rate(currency, date):
    """А1: (rate, multiplicity) of the currency on the date; the accounting currency is 1/1.

    None when the register has no record of the currency on or before the date.
    """
    from hivefirm.company.settings import get_setting

    if not currency or currency == get_setting("accounting_currency"):
        return 1.0, 1
    found = frappe.db.get_value(
        "Currency Rate",
        {"currency": currency, "rate_date": ["<=", str(date)[:10]]},
        ["rate", "multiplicity"],
        order_by="rate_date desc",
    )
    if not found:
        return None
    return float(found[0]), int(found[1] or 1)


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


def _apply_rate(doc):
    """Set the rate of the document currency on the document date; a missing rate is reported at save."""
    found = get_rate(doc.get("currency"), _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found


# ---------------------------------------------------------------- А2


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _has_amounts(doc):
    return float(doc.get("document_amount") or 0) > 0 or any(float(row.get("payment_amount") or 0) > 0 for row in _rows(doc))


def _recalculate_rows(doc, refresh_rate=True):
    """А2: the settlement rate of every row by its contract currency and the settlement amount."""
    rate = float(doc.get("exchange_rate") or 1)
    multiplicity = int(doc.get("exchange_multiplicity") or 1)
    for row in _rows(doc):
        contract_currency = (
            frappe.db.get_value("Counterparty Contract", row.contract, "settlement_currency") if row.get("contract") else None
        )
        payment = float(row.get("payment_amount") or 0)
        if not contract_currency or contract_currency == doc.get("currency"):
            row.settlement_rate, row.settlement_multiplicity = rate, multiplicity
            row.settlement_amount = payment
            continue
        if refresh_rate:
            found = get_rate(contract_currency, _date(doc))
            if found:
                row.settlement_rate, row.settlement_multiplicity = found
        settlement_rate = float(row.get("settlement_rate") or 0)
        settlement_multiplicity = int(row.get("settlement_multiplicity") or 1)
        if settlement_rate > 0:
            row.settlement_amount = round(
                payment * (rate / multiplicity) / (settlement_rate / settlement_multiplicity), 2
            )


# ---------------------------------------------------------------- creation and copy


def _user_organization():
    """The organization of the user (User Default), the constant default_organization is the fallback."""
    from hivefirm.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def main_cash_box(organization):
    """The main cash box of the organization: the one box, or the user's own box when it is of the organization."""
    if not organization:
        return None
    boxes = frappe.get_all("Cash Box", filters={"organization": organization, "deletion_mark": 0}, pluck="name")
    own = frappe.db.get_value("User Default", {"user": frappe.session.user}, "cash_box")
    if own in boxes:
        return own
    return boxes[0] if len(boxes) == 1 else None


@on_create(DOCTYPE)
def on_create_cash_payment(doc):
    doc.operation_kind = "supplier_payment"
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.document_amount = 0
    doc.organization = _user_organization()
    box = main_cash_box(doc.organization)
    if box:
        doc.cash_box = box
        values = frappe.db.get_value("Cash Box", box, ["currency", "cashier"], as_dict=True)
        doc.currency = values.currency
        doc.cashier = values.cashier
    _apply_rate(doc)
    doc.cash_flow_item = default_cash_flow_item(doc.operation_kind)


@on_copy(DOCTYPE)
def on_copy_cash_payment(doc, source):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.id_document = None
    _apply_rate(doc)
    _recalculate_rows(doc)


# ---------------------------------------------------------------- date


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    if _has_amounts(doc):
        confirm(CONFIRM_DATE, key="recalculate_rates")
    _apply_rate(doc)
    _recalculate_rows(doc)


# ---------------------------------------------------------------- kind


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    kind = doc.get("operation_kind")
    if _rows(doc):
        confirm(CONFIRM_DETAILS, key="clear_payment_details")
        doc.set(TABLE, [])
    for fieldname, kinds in KIND_FIELDS.items():
        if kind not in kinds:
            doc.set(fieldname, None)
    item = default_cash_flow_item(kind)
    if item:
        doc.cash_flow_item = item
    if kind in TABLE_KINDS:
        doc.document_amount = sum(float(row.get("payment_amount") or 0) for row in _rows(doc))


# ---------------------------------------------------------------- organization


def _foreign_contract_rows(doc):
    return [
        row
        for row in _rows(doc)
        if row.get("contract")
        and frappe.db.get_value("Counterparty Contract", row.contract, "organization") != doc.get("organization")
    ]


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = doc.get("organization")
    box = doc.get("cash_box")
    box_stays = bool(box) and frappe.db.get_value("Cash Box", box, "organization") == organization
    new_box = box if box_stays else main_cash_box(organization)
    new_currency = frappe.db.get_value("Cash Box", new_box, "currency") if new_box else None
    if new_currency and new_currency != doc.get("currency") and _has_amounts(doc):
        confirm(CONFIRM_CURRENCY, key="cash_box_currency")
    foreign = _foreign_contract_rows(doc)
    if foreign:
        confirm(CONFIRM_CONTRACTS, key="clear_foreign_contracts")
        for foreign_row in foreign:
            foreign_row.contract = None
    if doc.get("payroll_sheet") and frappe.db.get_value("Payroll Statement", doc.payroll_sheet, "organization") != organization:
        doc.payroll_sheet = None
    if doc.get("bank_account") and frappe.db.get_value("Bank Account", doc.bank_account, "owner") != organization:
        doc.bank_account = None
    if not box_stays:
        doc.cash_box = new_box
        if new_box:
            _apply_cash_box(doc)


# ---------------------------------------------------------------- cash box, currency, rate


def _apply_cash_box(doc):
    currency = frappe.db.get_value("Cash Box", doc.cash_box, "currency")
    if currency:
        doc.currency = currency
    _apply_rate(doc)
    _recalculate_rows(doc)


@on_change(DOCTYPE, "cash_box")
def on_change_cash_box(doc, row=None):
    if not doc.get("cash_box"):
        return
    currency = frappe.db.get_value("Cash Box", doc.cash_box, "currency")
    if currency and currency != doc.get("currency") and _has_amounts(doc):
        confirm(CONFIRM_CURRENCY, key="cash_box_currency")
    _apply_cash_box(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    """The currency is read-only: it changes only through the cash box."""
    currency = frappe.db.get_value("Cash Box", doc.cash_box, "currency") if doc.get("cash_box") else None
    if currency:
        doc.currency = currency


def _on_change_rate(doc, row=None):
    from hivefirm.company.settings import get_setting

    if doc.get("currency") and doc.currency == get_setting("accounting_currency"):
        doc.exchange_rate, doc.exchange_multiplicity = 1.0, 1
    _recalculate_rows(doc, refresh_rate=False)


on_change(DOCTYPE, "exchange_rate")(_on_change_rate)
on_change(DOCTYPE, "exchange_multiplicity")(_on_change_rate)
