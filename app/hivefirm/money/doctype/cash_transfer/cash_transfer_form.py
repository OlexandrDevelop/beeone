# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cash Transfer: behaviour of the header — creation, copy, date, organization, source/target kind, cash box,
bank account, payment purpose (GRO-245).

Source: docs/гроші/переміщення-коштів.md (Поведінка полів › Шапка). Currencies, rate and amounts are GRO-246,
choices of the fields GRO-247, checks GRO-248.
"""

import re

import frappe

from hivefirm.core.forms import confirm, on_change, on_copy, on_create
from hivefirm.money.doctype.bank_payment.bank_payment_form import main_bank_account
from hivefirm.money.doctype.cash_payment.cash_payment_form import (
    _user_organization,
    default_cash_flow_item,
    main_cash_box,
)

DOCTYPE = "Cash Transfer"
SIDES = ("source", "target")

CONFIRM_DATE = "Перерахувати курс на нову дату?"
PURPOSE_TEMPLATE = "Переміщення коштів з {source} на {target}"
PURPOSE_PATTERN = re.compile(r"^Переміщення коштів з .+ на .+$")

# kind -> (field suffix, DocType)
ACCOUNT_DOCTYPES = {"cash": ("cash_box", "Cash Box"), "bank": ("bank_account", "Bank Account")}


def _field(side, kind):
    return f"{side}_{ACCOUNT_DOCTYPES[kind][0]}"


def _account(doc, side):
    """The cash box or bank account of the side by its kind."""
    kind = doc.get(f"{side}_kind")
    return doc.get(_field(side, kind)) if kind in ACCOUNT_DOCTYPES else None


def _title(doc_type, name):
    return frappe.db.get_value(doc_type, name, "title") or name


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


# ---------------------------------------------------------------- defaults of a side


def _main_account(organization, kind):
    return main_cash_box(organization) if kind == "cash" else main_bank_account(organization)


def _clear_side(doc, side):
    for kind in ACCOUNT_DOCTYPES:
        doc.set(_field(side, kind), None)


def _fill_side(doc, side):
    """Clear both account fields of the side, set the main one of the organization for the kind, take its currency."""
    _clear_side(doc, side)
    kind = doc.get(f"{side}_kind")
    if kind in ACCOUNT_DOCTYPES:
        doc.set(_field(side, kind), _main_account(doc.get("organization"), kind))
    _apply_currency(doc, side)


def _apply_currency(doc, side):
    kind = doc.get(f"{side}_kind")
    account = _account(doc, side)
    if account:
        currency = frappe.db.get_value(ACCOUNT_DOCTYPES[kind][1], account, "currency")
        if currency:
            doc.set(f"{side}_currency", currency)


def _recalculate_conversion(doc):
    """Seam to GRO-246 (rate and target amount); only the same-currency case is settled here."""
    if doc.get("source_currency") and doc.get("source_currency") == doc.get("target_currency"):
        doc.exchange_rate, doc.exchange_multiplicity = 1, 1
        doc.target_amount = float(doc.get("source_amount") or 0)


# ---------------------------------------------------------------- payment purpose


def _rebuild_purpose(doc):
    """The purpose follows the source and target while it is empty or was built by the template; manual text stays."""
    source, target = _account(doc, "source"), _account(doc, "target")
    if not source or not target:
        return
    current = (doc.get("payment_purpose") or "").strip()
    if current and not PURPOSE_PATTERN.match(current):
        return
    text = PURPOSE_TEMPLATE.format(
        source=_title(ACCOUNT_DOCTYPES[doc.source_kind][1], source),
        target=_title(ACCOUNT_DOCTYPES[doc.target_kind][1], target),
    )
    doc.payment_purpose = text[:250]


# ---------------------------------------------------------------- balance of the source


def source_balance(doc):
    """The balance of the source by the register «Грошові кошти» on the end of the document day, in its currency."""
    from frappe.beeone.registers.query import balance

    rows = balance(
        "Cash Balance",
        at=_date(doc),
        filters={
            "organization": doc.get("organization"),
            "cash_kind": doc.get("source_kind"),
            "cash_account": _account(doc, "source"),
            "currency": doc.get("source_currency"),
        },
        resources=["amount_currency"],
    )
    return round(sum(float(r.get("amount_currency") or 0) for r in rows or []), 2)


def _check_balance(doc):
    """A warning only: an insufficient balance blocks the posting, not the editing."""
    source = _account(doc, "source")
    amount = float(doc.get("source_amount") or 0)
    if not source or amount <= 0:
        return
    available = source_balance(doc)
    if amount > available:
        name = _title(ACCOUNT_DOCTYPES[doc.source_kind][1], source)
        frappe.msgprint(
            f"Недостатньо коштів у {name}: залишок {available:,.2f}, потрібно {amount:,.2f}".replace(",", " ").replace(".", ","),
            indicator="orange",
            alert=True,
        )


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_cash_transfer(doc):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_organization()
    doc.source_kind = "cash"
    doc.target_kind = "bank"
    for side in SIDES:
        _fill_side(doc, side)
    doc.source_amount = 0
    doc.target_amount = 0
    doc.cash_flow_item = _transfer_item()
    _recalculate_conversion(doc)
    _rebuild_purpose(doc)


def _transfer_item():
    """The predefined Cash Flow Item «Переміщення коштів» (transfer); None when it does not exist."""
    from hivefirm.money.data.cash_flow_items import get_predefined

    try:
        return get_predefined("transfer")
    except KeyError:
        return default_cash_flow_item("to_bank")


@on_copy(DOCTYPE)
def on_copy_cash_transfer(doc, source):
    # the kinds, accounts, amounts, purpose and comment stay as in the original; the number is new at the first save
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()


# ---------------------------------------------------------------- date


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    if doc.get("source_currency") != doc.get("target_currency") or float(doc.get("source_amount") or 0) > 0:
        confirm(CONFIRM_DATE, key="recalculate_rates")
    _recalculate_conversion(doc)
    _check_balance(doc)


# ---------------------------------------------------------------- organization, kinds, accounts


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    for side in SIDES:
        _fill_side(doc, side)
    _recalculate_conversion(doc)
    _rebuild_purpose(doc)
    _check_balance(doc)


def _on_change_kind(doc, side):
    _fill_side(doc, side)
    _recalculate_conversion(doc)
    _rebuild_purpose(doc)
    _check_balance(doc)


@on_change(DOCTYPE, "source_kind")
def on_change_source_kind(doc, row=None):
    _on_change_kind(doc, "source")


@on_change(DOCTYPE, "target_kind")
def on_change_target_kind(doc, row=None):
    _on_change_kind(doc, "target")


def _on_change_account(doc, side):
    _apply_currency(doc, side)
    _recalculate_conversion(doc)
    _rebuild_purpose(doc)
    _check_balance(doc)


@on_change(DOCTYPE, "source_cash_box")
def on_change_source_cash_box(doc, row=None):
    _on_change_account(doc, "source")


@on_change(DOCTYPE, "source_bank_account")
def on_change_source_bank_account(doc, row=None):
    _on_change_account(doc, "source")


@on_change(DOCTYPE, "target_cash_box")
def on_change_target_cash_box(doc, row=None):
    _on_change_account(doc, "target")


@on_change(DOCTYPE, "target_bank_account")
def on_change_target_bank_account(doc, row=None):
    _on_change_account(doc, "target")
