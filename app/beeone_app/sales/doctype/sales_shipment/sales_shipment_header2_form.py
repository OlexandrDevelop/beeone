# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Shipment: «При створенні», «При зміні», choices and totals of the header — warehouse, department, prices,
currency, VAT, discounts, bank, business line, responsible (PRD-061).

Source of truth: docs/продажі/видаткова-накладна.md (sections «Підсумки документа», «Поведінка полів › Шапка»).
Prices and amounts of the rows are counted by A1–A3 of `customer_order/pricing.py` (PRD-023).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Sales Shipment"
ASSETS = "assets"
WAREHOUSE_TYPES = ["warehouse", "retail_store"]


def _exempt_vat_rate():
    """The predefined rate «Без ПДВ» (created when the database has none yet)."""
    name = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    if name:
        return name
    rate = frappe.get_doc({"doctype": "VAT Rate", "vat_name": "Без ПДВ", "vat_kind": "exempt", "rate": 0})
    rate.insert(ignore_permissions=True)
    return rate.name


def _document_date(doc):
    return str(pricing._get(doc, "posting_date") or frappe.utils.today())[:10]


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _read_rate(doc):
    """Rate and multiplicity of the currency of the document on its date."""
    rate, multiplicity = pricing._currency_rate(pricing._get(doc, "currency"), _document_date(doc))
    pricing._set(doc, "exchange_rate", float(rate))
    pricing._set(doc, "exchange_multiplicity", int(multiplicity))


def _rows(doc):
    return list(pricing._get(doc, pricing.TABLE, []))


def _asset_rows(doc):
    return list(pricing._get(doc, ASSETS, []))


def _recalc_vat(doc):
    """A2 step 4 for the rows of «Запаси» and «Майно» (amounts stay)."""
    for row in _rows(doc) + _asset_rows(doc):
        pricing._count_vat(doc, row)


def _refill_prices(doc):
    """A3 for the rows of «Запаси» (the totals are counted by @totals)."""
    for row in _rows(doc):
        price, warning = pricing.price_for_row(doc, row)
        pricing._set(row, "price", price)
        pricing.recalc_row(doc, row)
        if warning:
            frappe.msgprint(warning, indicator="orange")


# ---------------------------------------------------------------- on create


@on_create(DOCTYPE)
def on_create_sales_shipment(doc):
    user_default = (
        frappe.db.get_value("User Default", {"user": frappe.session.user}, ["warehouse", "department"], as_dict=True)
        or {}
    )
    if not pricing._get(doc, "warehouse"):
        pricing._set(doc, "warehouse", user_default.get("warehouse") or _setting("default_warehouse"))
    if not pricing._get(doc, "department"):
        pricing._set(doc, "department", user_default.get("department") or _setting("default_department"))
    if not pricing._get(doc, "responsible"):
        employee = frappe.db.get_value(
            "Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name"
        )
        pricing._set(doc, "responsible", employee)
    if not pricing._get(doc, "currency"):
        pricing._set(doc, "currency", _setting("accounting_currency"))
    if not pricing._get(doc, "business_line"):
        pricing._set(doc, "business_line", _setting("default_business_line"))
    _read_rate(doc)


@on_copy(DOCTYPE)
def on_copy_sales_shipment(doc, source):
    comment = pricing._get(source, "comment")
    if comment:
        pricing._set(doc, "comment", comment)


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "warehouse")
def on_change_warehouse(doc, row=None):
    warehouse = pricing._get(doc, "warehouse")
    for line in _rows(doc):
        bin_ = pricing._get(line, "bin")
        if bin_ and frappe.db.get_value("Storage Bin", bin_, "warehouse") != warehouse:
            pricing._set(line, "bin", None)


@on_change(DOCTYPE, "price_type")
def on_change_price_type(doc, row=None):
    price_type = pricing._get(doc, "price_type")
    if not price_type:
        return
    if pricing._get(doc, "vat_taxation") != "not_taxable":
        includes_vat = frappe.db.get_value("Price Type", price_type, "amount_includes_vat")
        pricing._set(doc, "amount_includes_vat", 1 if includes_vat else 0)
    if _rows(doc):
        confirm("Перезаповнити ціни?")
    _refill_prices(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    _read_rate(doc)
    if _rows(doc):
        confirm("Перерахувати ціни у нову валюту?")
    if pricing._get(doc, "price_type"):
        _refill_prices(doc)


@on_change(DOCTYPE, "exchange_rate")
def on_change_exchange_rate(doc, row=None):
    """A change of the rate does not change the amounts of the rows."""


@on_change(DOCTYPE, "amount_includes_vat")
def on_change_amount_includes_vat(doc, row=None):
    _recalc_vat(doc)


@on_change(DOCTYPE, "vat_taxation")
def on_change_vat_taxation(doc, row=None):
    taxation = pricing._get(doc, "vat_taxation")
    if taxation == "not_taxable":
        exempt = _exempt_vat_rate()
        for line in _rows(doc) + _asset_rows(doc):
            pricing._set(line, "vat_rate", exempt)
    elif taxation == "taxable":
        for line in _rows(doc):
            vat_rate = frappe.db.get_value("Item", pricing._get(line, "item"), "vat_rate")
            if vat_rate:
                pricing._set(line, "vat_rate", vat_rate)
        # the rate of an asset is not stored anywhere (no `default_vat_rate` yet): the rate of the row stays
    _recalc_vat(doc)


def _discount_percent(doc):
    discount_type = pricing._get(doc, "discount_type")
    if discount_type:
        percent, nature = frappe.db.get_value("Discount Type", discount_type, ["percent", "nature"])
        return -pricing._dec(percent) if nature == "markup" else pricing._dec(percent)
    discount_card = pricing._get(doc, "discount_card")
    if discount_card:
        return pricing._dec(frappe.db.get_value("Discount Card", discount_card, "current_percent"))
    return pricing._dec(0)


def _recalc_discounts(doc):
    percent = float(_discount_percent(doc))
    for row in _rows(doc):
        pricing._set(row, "discount_percent", percent)
        pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "discount_type")
def on_change_discount_type(doc, row=None):
    _recalc_discounts(doc)


@on_change(DOCTYPE, "discount_card")
def on_change_discount_card(doc, row=None):
    card = pricing._get(doc, "discount_card")
    if card and not pricing._get(doc, "counterparty"):
        owner = frappe.db.get_value("Discount Card", card, "owner_counterparty")
        if owner:
            pricing._set(doc, "counterparty", owner)
    _recalc_discounts(doc)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "warehouse")
def warehouse_choice(doc, row=None):
    return {"unit_type": ["in", WAREHOUSE_TYPES], "deletion_mark": 0}


@choice(DOCTYPE, "processor_warehouse")
def processor_warehouse_choice(doc, row=None):
    return {"unit_type": ["in", WAREHOUSE_TYPES], "deletion_mark": 0}


@choice(DOCTYPE, "department")
def department_choice(doc, row=None):
    return {"unit_type": "department", "deletion_mark": 0}


@choice(DOCTYPE, "bank_account")
def bank_account_choice(doc, row=None):
    return {"owner_doctype": "Organization", "owner": doc.get("organization") or ""}


@choice(DOCTYPE, "discount_card")
def discount_card_choice(doc, row=None):
    return {"owner_counterparty": ["in", [doc.get("counterparty") or "", ""]]}


@choice(DOCTYPE, "responsible")
def responsible_choice(doc, row=None):
    filters = {"state": ["!=", "dismissed"]}
    if doc.get("organization"):
        filters["organization"] = doc.get("organization")
    return filters


# `price_type`, `currency` and `business_line`: records marked for deletion are excluded by the universal Link rule.


# ---------------------------------------------------------------- totals


@totals(DOCTYPE)
def calc_sales_shipment_totals(doc):
    inventory = _rows(doc)
    assets = _asset_rows(doc)

    def total(rows, field):
        return float(sum((pricing._dec(pricing._get(row, field)) for row in rows), pricing._dec(0)))

    pricing._set(doc, "document_amount", total(inventory + assets, "total"))
    pricing._set(doc, "vat_amount", total(inventory + assets, "vat_amount"))
    pricing._set(doc, "discount_amount", total(inventory, "discount_amount"))
