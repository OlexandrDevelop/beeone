# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: «При зміні», choices and visibility of contract, prices, currency, VAT, business line, period, totals (PRD-091).

Source of truth: docs/продажі/акт-виконаних-робіт.md (section «Поведінка полів › Шапка», «Підсумки документа»).
Rows of «Послуги» are counted by `pricing.py` (PRD-023); the save checks of this part are in
`service_act_prices_checks.py`.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_create, totals
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.service_act import service_act_parties_form as parties

DOCTYPE = "Service Act"
TABLE = "services"


def _setting(fieldname):
    return parties._setting(fieldname)


def _rows(doc):
    return parties._rows(doc)


def _recalc_rows(doc):
    for row in _rows(doc):
        pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc, (TABLE,))


# ---------------------------------------------------------------- discounts


def _type_percent(doc):
    discount_type = pricing._get(doc, "discount_type")
    if not discount_type:
        return 0.0
    percent, nature = frappe.db.get_value("Discount Type", discount_type, ["percent", "nature"])
    value = pricing._dec(percent)
    return float(-value if nature == "markup" else value)


@on_change(DOCTYPE, "discount_type")
def on_change_discount_type(doc, row=None):
    percent = _type_percent(doc)
    for line in _rows(doc):
        pricing._set(line, "discount_percent", percent)
        pricing.recalc_row(doc, line)
    pricing.recalc_totals(doc, (TABLE,))


@choice(DOCTYPE, "discount_type")
def discount_type_choice(doc, row=None):
    return {"deletion_mark": 0}


# ---------------------------------------------------------------- price type, currency, rate, VAT


@on_change(DOCTYPE, "price_type")
def on_change_price_type(doc, row=None):
    price_type = pricing._get(doc, "price_type")
    if not price_type:
        return
    includes_vat = frappe.db.get_value("Price Type", price_type, "amount_includes_vat")
    pricing._set(doc, "amount_includes_vat", 1 if includes_vat else 0)
    if _rows(doc):
        confirm("Змінився вид цін. Перезаповнити ціни?")
        parties._refill_prices(doc)


@choice(DOCTYPE, "price_type", message="Вид цін „{значення}“ не використовується для продажу")
def price_type_choice(doc, row=None):
    return {"for_sale": 1}


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    old_rate = pricing._dec(pricing._get(doc, "exchange_rate", 1)) or pricing.Decimal(1)
    old_multiplicity = pricing._dec(pricing._get(doc, "exchange_multiplicity", 1)) or pricing.Decimal(1)
    new_rate, new_multiplicity = pricing._currency_rate(pricing._get(doc, "currency"), parties._date(doc))
    if _rows(doc):
        confirm("Змінилася валюта документа. Перерахувати ціни в нову валюту?")
    pricing._set(doc, "exchange_rate", float(new_rate))
    pricing._set(doc, "exchange_multiplicity", int(new_multiplicity))
    ratio = (old_rate / old_multiplicity) / (new_rate / new_multiplicity)
    for line in _rows(doc):
        price = pricing._round2(pricing._dec(pricing._get(line, "price")) * ratio)
        pricing._set(line, "price", float(price))
        pricing.recalc_row(doc, line)
    pricing.recalc_totals(doc, (TABLE,))


@on_change(DOCTYPE, "exchange_rate")
def on_change_exchange_rate(doc, row=None):
    """A change of the rate does not change the amounts of the document."""


@on_change(DOCTYPE, "exchange_multiplicity")
def on_change_exchange_multiplicity(doc, row=None):
    """A change of the multiplicity does not change the amounts of the document."""


@on_change(DOCTYPE, "amount_includes_vat")
def on_change_amount_includes_vat(doc, row=None):
    _recalc_rows(doc)


def _exempt_vat_rate():
    name = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    if name:
        return name
    created = frappe.get_doc({"doctype": "VAT Rate", "vat_name": "Без ПДВ", "vat_kind": "exempt", "rate": 0})
    created.insert(ignore_permissions=True)
    return created.name


@on_change(DOCTYPE, "vat_taxation")
def on_change_vat_taxation(doc, row=None):
    not_taxable = pricing._get(doc, "vat_taxation") == "not_taxable"
    exempt = _exempt_vat_rate() if not_taxable else None
    for line in _rows(doc):
        if not_taxable:
            pricing._set(line, "vat_rate", exempt)
            pricing._set(line, "vat_amount", 0)
        else:
            item_rate = frappe.db.get_value("Item", pricing._get(line, "item"), "vat_rate")
            if item_rate:
                pricing._set(line, "vat_rate", item_rate)
        pricing.recalc_row(doc, line)
    pricing.recalc_totals(doc, (TABLE,))


# ---------------------------------------------------------------- contract


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    contract = pricing._get(doc, "contract")
    values = {}
    if contract:
        meta = frappe.get_meta("Counterparty Contract")
        fields = ["settlement_currency"] + [f for f in ("price_type", "discount_type") if meta.has_field(f)]
        values = frappe.db.get_value("Counterparty Contract", contract, fields, as_dict=True) or {}
    if values.get("settlement_currency"):
        pricing._set(doc, "currency", values["settlement_currency"])
        on_change_currency(doc)
    price_type = values.get("price_type") or parties._user_default("sale_price_type") or _setting(
        "default_sales_price_type"
    )
    if price_type:
        pricing._set(doc, "price_type", price_type)
        pricing._set(
            doc,
            "amount_includes_vat",
            1 if frappe.db.get_value("Price Type", price_type, "amount_includes_vat") else 0,
        )
    pricing._set(doc, "discount_type", values.get("discount_type"))
    on_change_discount_type(doc)
    if _rows(doc):
        confirm("Перезаповнити ціни?")
        parties._refill_prices(doc)


# ---------------------------------------------------------------- business line, responsible


@on_create(DOCTYPE)
def on_create_prices(doc):
    if not pricing._get(doc, "business_line"):
        pricing._set(doc, "business_line", _setting("default_business_line"))
    pricing._set(doc, "responsible", _user_employee())


def _user_employee():
    return frappe.db.get_value(
        "Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"], "deletion_mark": 0}, "name"
    )


@choice(DOCTYPE, "business_line")
def business_line_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "responsible")
def responsible_choice(doc, row=None):
    filters = {"state": ["!=", "dismissed"]}
    if pricing._get(doc, "organization"):
        filters["organization"] = pricing._get(doc, "organization")
    return filters


# ---------------------------------------------------------------- totals


@totals(DOCTYPE)
def calc_service_act_totals(doc):
    pricing.renumber(doc, TABLE)
    pricing.recalc_totals(doc, (TABLE,))


# ---------------------------------------------------------------- visibility


def hidden_fields(doc):
    """Header fields hidden by the functional options and columns of the rows hidden by `vat_taxation`."""
    hidden = set()
    if not _setting("use_multi_currency"):
        hidden.add("currency")
    if not _setting("use_discounts"):
        hidden.add("discount_type")
    if frappe.db.count("Business Line", {"deletion_mark": 0}) <= 1:
        hidden.add("business_line")
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        hidden.update((f"{TABLE}.vat_rate", f"{TABLE}.vat_amount", f"{TABLE}.total"))
    return hidden


def read_only_fields(doc):
    return {"owner", "document_amount", "vat_amount", "discount_amount"}


PRICES_DIALOG_FIELDS = (
    "price_type",
    "currency",
    "exchange_rate",
    "exchange_multiplicity",
    "amount_includes_vat",
    "vat_taxation",
)
