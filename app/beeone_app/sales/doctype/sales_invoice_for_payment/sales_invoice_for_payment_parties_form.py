# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: «При створенні», «При копіюванні», «При зміні», choices and save checks of the header —
number, date, organization, counterparty, contract, customer order (PRD-040).

Source of truth: docs/продажі/рахунок-на-оплату.md (section «Поведінка полів › Шапка»).
The handler of `customer_order` (fill by the order) is in PRD-047, the contract chain in PRD-041.
"""

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, getdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_registry import save_check

DOCTYPE = "Sales Invoice for Payment"
CONTRACT_KIND = "with_customer"
DEFAULT_PAYMENT_DAYS = 3


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _rows(doc):
    return pricing.sale_rows(doc)  # «Товари» and «Послуги» (T-2760)


def _date(doc):
    return str(pricing._get(doc, "posting_date") or frappe.utils.today())[:10]


def _read_rate(doc):
    """Rate and multiplicity on the date of the document for a currency other than the accounting one."""
    currency = pricing._get(doc, "currency")
    if not currency or currency == _setting("accounting_currency"):
        return
    rate, multiplicity = pricing._currency_rate(currency, _date(doc))
    pricing._set(doc, "exchange_rate", float(rate))
    pricing._set(doc, "exchange_multiplicity", int(multiplicity))


def _policy_taxation(doc):
    """`vat_taxation` by the accounting policy of the organization on the date of the document; None without policy."""
    organization = pricing._get(doc, "organization")
    if not organization:
        return None
    vat_payer = frappe.db.get_value(
        "Accounting Policy",
        {"organization": organization, "valid_from": ["<=", _date(doc)]},
        "vat_payer",
        order_by="valid_from desc",
    )
    if vat_payer is None:
        return None
    return "taxable" if vat_payer else "not_taxable"


def _user_organization():
    """The main organization of the user (User Default), otherwise the only one (default_organization)."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import single_value

    return single_value("organization")


def _main_contract(counterparty, organization):
    """The main contract «З покупцем» of the counterparty for the organization.

    `Counterparty.main_contract` is used when the structure has it; until then the only live contract of the kind
    is taken, with several of them the contract stays empty.
    """
    if not counterparty:
        return None
    filters = {"counterparty": counterparty, "contract_kind": CONTRACT_KIND, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    if frappe.get_meta("Counterparty").has_field("main_contract"):
        main = frappe.db.get_value("Counterparty", counterparty, "main_contract")
        if main and frappe.db.exists("Counterparty Contract", {**filters, "name": main}):
            return main
        return None
    found = frappe.get_all("Counterparty Contract", filters=filters, pluck="name", limit=2)
    return found[0] if len(found) == 1 else None


def _main_bank_account(organization):
    """The main bank account of the organization (the only open one when there is no flag of the main one)."""
    if not organization:
        return None
    filters = {"owner_doctype": "Organization", "owner": organization, "deletion_mark": 0, "is_closed": 0}
    meta = frappe.get_meta("Bank Account")
    for flag in ("is_main", "is_default"):
        if meta.has_field(flag):
            main = frappe.db.get_value("Bank Account", {**filters, flag: 1}, "name")
            if main:
                return main
    found = frappe.get_all("Bank Account", filters=filters, pluck="name", limit=2)
    return found[0] if len(found) == 1 else None


def _shift_due_date(doc, days):
    due = pricing._get(doc, "due_date")
    if due:
        pricing._set(doc, "due_date", str(add_days(getdate(due), days)))


# ---------------------------------------------------------------- on create / on copy


@on_create(DOCTYPE)
def on_create_parties(doc):
    pricing._set(doc, "name", None)
    pricing._set(doc, "posting_date", frappe.utils.nowdate())
    pricing._set(doc, "posting_time", frappe.utils.nowtime())
    if not pricing._get(doc, "organization"):
        pricing._set(doc, "organization", _user_organization())
    pricing._set(doc, "owner", frappe.session.user)
    if not pricing._get(doc, "responsible"):
        pricing._set(
            doc,
            "responsible",
            frappe.db.get_value("Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name"),
        )
    pricing._set(doc, "due_date", str(add_days(getdate(_date(doc)), DEFAULT_PAYMENT_DAYS)))
    pricing._set(doc, "valid_until", None)
    pricing._set(doc, "amount_includes_vat", 1)


@on_copy(DOCTYPE)
def on_copy_parties(doc, source):
    old_date = pricing._get(source, "posting_date")
    old_due = pricing._get(source, "due_date")
    term = date_diff(getdate(old_due), getdate(old_date)) if old_due and old_date else DEFAULT_PAYMENT_DAYS
    pricing._set(doc, "name", None)
    pricing._set(doc, "valid_until", None)
    pricing._set(doc, "posting_date", frappe.utils.nowdate())
    pricing._set(doc, "posting_time", frappe.utils.nowtime())
    _read_rate(doc)
    pricing._set(doc, "due_date", str(add_days(getdate(_date(doc)), term)))


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    # the previous date: the saved one; for a document not saved yet the caller may pass `_previous_posting_date`
    old = None
    name = pricing._get(doc, "name")
    if name and frappe.db.exists(DOCTYPE, name):
        old = frappe.db.get_value(DOCTYPE, name, "posting_date")
    old = old or pricing._get(doc, "_previous_posting_date")
    _read_rate(doc)
    taxation = _policy_taxation(doc)
    if taxation:
        pricing._set(doc, "vat_taxation", taxation)
    if old:
        _shift_due_date(doc, date_diff(getdate(_date(doc)), getdate(old)))
    if _rows(doc):
        confirm("Дата змінилася. Перезаповнити ціни на нову дату?")
        pricing.refill_prices(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = pricing._get(doc, "organization")
    pricing._set(doc, "contract", _main_contract(pricing._get(doc, "counterparty"), organization))
    pricing._set(doc, "bank_account", _main_bank_account(organization))
    taxation = _policy_taxation(doc)
    if taxation:
        pricing._set(doc, "vat_taxation", taxation)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    counterparty = pricing._get(doc, "counterparty")
    pricing._set(doc, "contract", _main_contract(counterparty, pricing._get(doc, "organization")))
    card = pricing._get(doc, "discount_card")
    if card:
        owner = frappe.db.get_value("Discount Card", card, "owner_counterparty")
        if owner and owner != counterparty:
            pricing._set(doc, "discount_card", None)
    order = pricing._get(doc, "customer_order")
    if order and frappe.db.get_value("Customer Order", order, "counterparty") != counterparty:
        pricing._set(doc, "customer_order", None)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "counterparty", message="Контрагент „{значення}“ не підходить для рахунку")
def counterparty_choice(doc, row=None):
    return {"deletion_mark": 0, "is_group": 0, "is_customer": 1}


@choice(DOCTYPE, "contract", message="Договір „{значення}“ не підходить для цього документа")
def contract_choice(doc, row=None):
    return {
        "counterparty": pricing._get(doc, "counterparty") or "",
        "organization": pricing._get(doc, "organization") or "",
        "contract_kind": CONTRACT_KIND,
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "customer_order", message="Замовлення „{значення}“ не підходить для цього документа")
def customer_order_choice(doc, row=None):
    canceled = frappe.get_all("Customer Order State", filters={"state_group": "canceled"}, pluck="name")
    filters = {
        "counterparty": pricing._get(doc, "counterparty") or "",
        "organization": pricing._get(doc, "organization") or "",
        "deletion_mark": 0,
    }
    if canceled:
        filters["order_state"] = ["not in", canceled]
    return filters


# ---------------------------------------------------------------- save checks


@save_check
def check_parties(doc):
    for fieldname, label in (("organization", "Організація"), ("counterparty", "Контрагент")):
        if not doc.get(fieldname):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(label)), frappe.MandatoryError)
    _check_number(doc)
    _check_counterparty(doc)
    _check_contract(doc)
    _check_order(doc)


def _check_number(doc):
    """The number is unique within the organization and the year."""
    if not doc.get("name"):
        return
    year = str(doc.get("posting_date") or "")[:4]
    others = frappe.get_all(
        DOCTYPE,
        filters={"name": ["!=", doc.name], "organization": doc.organization, "docstatus": ["<", 2]},
        fields=["name", "posting_date"],
    )
    # the name of a new document is the number itself: another record with the same number is a duplicate
    clash = frappe.db.get_value(DOCTYPE, {"name": doc.name, "organization": doc.organization}, "posting_date")
    if clash is not None and doc.is_new() and str(clash)[:4] == year:
        frappe.throw(_("Номер „{0}“ уже використовується").format(doc.name), frappe.DuplicateEntryError)
    for other in others:
        if other.name == doc.name and str(other.posting_date or "")[:4] == year:
            frappe.throw(_("Номер „{0}“ уже використовується").format(doc.name), frappe.DuplicateEntryError)


def _check_counterparty(doc):
    if frappe.db.get_value("Counterparty", doc.counterparty, "is_group"):
        frappe.throw(
            _("„{0}“ — група контрагентів, вибрати можна лише елемент").format(doc.counterparty),
            frappe.ValidationError,
        )


def _check_contract(doc):
    if not doc.get("contract"):
        return
    contract = frappe.db.get_value(
        "Counterparty Contract", doc.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
    )
    if not contract or (contract.counterparty, contract.organization, contract.contract_kind) != (
        doc.counterparty,
        doc.organization,
        CONTRACT_KIND,
    ):
        frappe.throw(
            _("Договір „{0}“ не належить контрагенту „{1}“").format(doc.contract, doc.counterparty),
            frappe.ValidationError,
        )


def _check_order(doc):
    if not doc.get("customer_order"):
        return
    owner = frappe.db.get_value("Customer Order", doc.customer_order, "counterparty")
    if owner != doc.counterparty:
        frappe.throw(
            _("Замовлення „{0}“ належить іншому контрагенту").format(doc.customer_order), frappe.ValidationError
        )
