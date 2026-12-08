# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Invoice for Payment: «При зміні», choices and totals of the header — contract, price type, currency, rate,
VAT, discounts, bank account, responsible (PRD-041).

Source of truth: docs/продажі/рахунок-на-оплату.md (sections «Підсумки документа», «Поведінка полів › Шапка»).
Prices and amounts of the rows are counted by A1–A3 of `pricing.py` (PRD-023); the behaviour of price type, currency,
rate, VAT and discounts is the one of the customer order, so its handlers are reused as plain functions.
The save checks of this part are in `sales_invoice_for_payment_prices_checks.py`.
"""

import frappe
from frappe.utils import add_days, getdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, totals
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order import customer_order_prices_form as order_form

DOCTYPE = "Sales Invoice for Payment"
CONTRACT_KIND = "with_customer"
DEFAULT_PAYMENT_DAYS = 3


def _setting(fieldname):
    return order_form._setting(fieldname)


def _user_price_type():
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, "sale_price_type")


# ---------------------------------------------------------------- contract


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    contract = pricing._get(doc, "contract")
    values = {}
    if contract:
        meta = frappe.get_meta("Counterparty Contract")
        fields = ["settlement_currency", "payment_term_days"] + [
            f for f in ("price_type", "discount_type") if meta.has_field(f)
        ]
        values = frappe.db.get_value("Counterparty Contract", contract, fields, as_dict=True) or {}
    if values.get("settlement_currency"):
        pricing._set(doc, "currency", values["settlement_currency"])
        rate, multiplicity = order_form._rate_on_date(doc)
        pricing._set(doc, "exchange_rate", float(rate))
        pricing._set(doc, "exchange_multiplicity", int(multiplicity))
    price_type = values.get("price_type") or _setting("default_sales_price_type")
    if price_type:
        pricing._set(doc, "price_type", price_type)
        includes_vat = frappe.db.get_value("Price Type", price_type, "amount_includes_vat")
        pricing._set(doc, "amount_includes_vat", 1 if includes_vat else 0)
    pricing._set(doc, "discount_type", values.get("discount_type"))
    days = int(values.get("payment_term_days") or 0) or DEFAULT_PAYMENT_DAYS
    base = str(pricing._get(doc, "posting_date") or frappe.utils.today())[:10]
    pricing._set(doc, "due_date", str(add_days(getdate(base), days)))
    percent = float(order_form.current_discount_percent(doc))
    for line in order_form._rows(doc):
        pricing._set(line, "discount_percent", percent)
    if order_form._rows(doc):
        confirm("Перезаповнити ціни?")
    pricing.refill_prices(doc)


# ---------------------------------------------------------------- price type, currency, rate, VAT, discounts


@on_change(DOCTYPE, "price_type")
def on_change_price_type(doc, row=None):
    price_type = pricing._get(doc, "price_type")
    if not price_type:
        return
    includes_vat = frappe.db.get_value("Price Type", price_type, "amount_includes_vat")
    pricing._set(doc, "amount_includes_vat", 1 if includes_vat else 0)
    order_form._recalc_vat(doc)
    if order_form._rows(doc):
        confirm("Змінився вид цін. Перезаповнити ціни?")
        pricing.refill_prices(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    order_form.on_change_currency(doc)


@on_change(DOCTYPE, "exchange_rate")
def on_change_exchange_rate(doc, row=None):
    """A change of the rate does not change the amounts of the document."""


@on_change(DOCTYPE, "exchange_multiplicity")
def on_change_exchange_multiplicity(doc, row=None):
    """A change of the multiplicity does not change the amounts of the document."""


@on_change(DOCTYPE, "amount_includes_vat")
def on_change_amount_includes_vat(doc, row=None):
    order_form._recalc_vat(doc)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "vat_taxation")
def on_change_vat_taxation(doc, row=None):
    order_form.on_change_vat_taxation(doc)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "discount_type")
def on_change_discount_type(doc, row=None):
    order_form._apply_discount(doc)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "discount_card")
def on_change_discount_card(doc, row=None):
    order_form.on_change_discount_card(doc)
    pricing.recalc_totals(doc)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "price_type", message="Вид цін „{значення}“ не використовується для продажу")
def price_type_choice(doc, row=None):
    return {"for_sale": 1, "deletion_mark": 0}


@choice(DOCTYPE, "discount_type")
def discount_type_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "discount_card")
def discount_card_choice(doc, row=None):
    return {"owner_counterparty": ["in", [pricing._get(doc, "counterparty") or "", ""]]}


@choice(DOCTYPE, "bank_account", message="Банківський рахунок „{значення}“ не належить організації")
def bank_account_choice(doc, row=None):
    return {
        "owner_doctype": "Organization",
        "owner": pricing._get(doc, "organization") or "",
        "is_closed": 0,
        "deletion_mark": 0,
        "currency": ["in", [pricing._get(doc, "currency") or "", _setting("accounting_currency") or ""]],
    }


@choice(DOCTYPE, "responsible", message="Співробітник „{значення}“ не підходить для цього документа")
def responsible_choice(doc, row=None):
    return {
        "organization": pricing._get(doc, "organization") or "",
        "state": ["!=", "dismissed"],
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "inventory.vat_rate", message="Для документа без ПДВ доступна лише ставка „Без ПДВ“")
def vat_rate_choice(doc, row=None):
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        return {"vat_kind": "exempt"}
    return {}


# ---------------------------------------------------------------- visibility, read-only, totals


def hidden_fields(doc):
    """Header fields hidden by the functional options and by `vat_taxation`."""
    hidden = set()
    if not _setting("use_contracts"):
        hidden.add("contract")
    if not _setting("use_multi_currency"):
        hidden.add("currency")
    if not _setting("use_discounts"):
        hidden.update(("discount_type", "discount_amount"))
    if not _setting("use_discount_cards"):
        hidden.add("discount_card")
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        hidden.add("vat_amount")
        hidden.update(f"{t}.{c}" for t in ("inventory", "services") for c in ("vat_rate", "vat_amount", "total"))
    return hidden


def read_only_fields(doc):
    """`amount_includes_vat` is read-only unless the document is taxed with VAT; the totals never change by hand."""
    fields = {"document_amount", "vat_amount", "discount_amount", "owner"}
    if pricing._get(doc, "vat_taxation") != "taxable":
        fields.add("amount_includes_vat")
    return fields


@totals(DOCTYPE)
def calc_invoice_totals(doc):
    for table in pricing.SALE_TABLES:
        pricing.renumber(doc, table)
    pricing.recalc_totals(doc)
