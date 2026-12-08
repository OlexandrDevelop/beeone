# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: «При зміні» and choices of the header — contract, price type, currency, rate, VAT, discounts (PRD-021).

Source of truth: docs/продажі/замовлення-покупця.md (sections «Поведінка полів › Шапка»: Договір, Вид цін,
Валюта документа, Курс і Кратність, Ціна включає ПДВ, Оподаткування ПДВ, Вид знижки, Дисконтна картка).
Prices and amounts of the rows are counted by A1–A3 of `pricing.py` (PRD-023); the save checks of this part are in
`customer_order_prices_checks.py`.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change
from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Customer Order"
CONTRACT_KIND = "with_customer"
HUNDRED = pricing.Decimal(100)


def _setting(fieldname):
    """A constant of BeeOne Settings; None when the setting does not exist."""
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def _rows(doc):
    """The rows of «Товари» and «Послуги» (the order of sale T-2755, the invoice T-2760)."""
    return pricing.sale_rows(doc)


def _document_date(doc):
    return str(pricing._get(doc, "posting_date") or frappe.utils.today())[:10]


def _rate_on_date(doc):
    """(rate, multiplicity) of the currency of the document on its date; the accounting currency is 1/1."""
    return pricing._currency_rate(pricing._get(doc, "currency"), _document_date(doc))


def _vat_rate_of_kind(vat_kind, rate, name):
    """The predefined VAT rate of the kind (created when the database has none yet)."""
    found = frappe.db.get_value("VAT Rate", {"vat_kind": vat_kind, "rate": rate}, "name")
    if found:
        return found
    created = frappe.get_doc({"doctype": "VAT Rate", "vat_name": name, "vat_kind": vat_kind, "rate": rate})
    created.insert(ignore_permissions=True)
    return created.name


def _exempt_vat_rate():
    """The rate «Без ПДВ»."""
    name = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
    return name or _vat_rate_of_kind("exempt", 0, "Без ПДВ")


def _zero_vat_rate():
    """The rate «0 %» for the export (ПКУ ст. 195)."""
    return _vat_rate_of_kind("taxable", 0, "0 %")


def _recalc_vat(doc):
    """A2 steps 4–6 for every row: `vat_amount` and `total` (the prices and amounts stay)."""
    for row in _rows(doc):
        pricing._count_vat(doc, row)


def _recalc_rows(doc):
    for row in _rows(doc):
        pricing.recalc_row(doc, row)


# ---------------------------------------------------------------- discounts


def _type_percent(doc):
    discount_type = pricing._get(doc, "discount_type")
    if not discount_type:
        return pricing.Decimal(0)
    percent, nature = frappe.db.get_value("Discount Type", discount_type, ["percent", "nature"])
    return -pricing._dec(percent) if nature == "markup" else pricing._dec(percent)


def _card_percent(doc):
    card = pricing._get(doc, "discount_card")
    if not card:
        return pricing.Decimal(0)
    return pricing._dec(frappe.db.get_value("Discount Card", card, "current_percent"))


def current_discount_percent(doc):
    """The greater of the percent of the discount type and the discount of the card (they are not summed).

    A markup (the type of the nature «Націнка», a negative percent) is not a discount to compare with the card: it applies as is."""
    percent = _type_percent(doc)
    if percent < 0:
        return percent
    return max(percent, _card_percent(doc))


def _apply_discount(doc):
    percent = float(current_discount_percent(doc))
    for row in _rows(doc):
        pricing._set(row, "discount_percent", percent)
        pricing.recalc_row(doc, row)


@on_change(DOCTYPE, "discount_type")
def on_change_discount_type(doc, row=None):
    _apply_discount(doc)


@on_change(DOCTYPE, "discount_card")
def on_change_discount_card(doc, row=None):
    card = pricing._get(doc, "discount_card")
    if card and not pricing._get(doc, "counterparty"):
        owner = frappe.db.get_value("Discount Card", card, "owner_counterparty")
        if owner:
            pricing._set(doc, "counterparty", owner)
    _apply_discount(doc)


# ---------------------------------------------------------------- price type, currency, rate, VAT


@on_change(DOCTYPE, "price_type")
def on_change_price_type(doc, row=None):
    price_type = pricing._get(doc, "price_type")
    if not price_type:
        return
    includes_vat = frappe.db.get_value("Price Type", price_type, "amount_includes_vat")
    pricing._set(doc, "amount_includes_vat", 1 if includes_vat else 0)
    _recalc_vat(doc)
    if _rows(doc):
        confirm("Змінився вид цін. Перезаповнити ціни?")
        pricing.refill_prices(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    old_rate = pricing._dec(pricing._get(doc, "exchange_rate", 1)) or pricing.Decimal(1)
    old_multiplicity = pricing._dec(pricing._get(doc, "exchange_multiplicity", 1)) or pricing.Decimal(1)
    new_rate, new_multiplicity = _rate_on_date(doc)
    if _rows(doc):
        confirm("Змінилася валюта документа. Перерахувати ціни в нову валюту?")
    pricing._set(doc, "exchange_rate", float(new_rate))
    pricing._set(doc, "exchange_multiplicity", int(new_multiplicity))
    # the prices follow the rate, they are not read from the price list again (A3 is the command «Перезаповнити ціни»)
    ratio = (old_rate / old_multiplicity) / (new_rate / new_multiplicity)
    for line in _rows(doc):
        price = pricing._round2(pricing._dec(pricing._get(line, "price")) * ratio)
        pricing._set(line, "price", float(price))
        pricing.recalc_row(doc, line)


@on_change(DOCTYPE, "exchange_rate")
def on_change_exchange_rate(doc, row=None):
    """A change of the rate does not change the amounts of the document."""


@on_change(DOCTYPE, "exchange_multiplicity")
def on_change_exchange_multiplicity(doc, row=None):
    """A change of the multiplicity does not change the amounts of the document."""


@on_change(DOCTYPE, "amount_includes_vat")
def on_change_amount_includes_vat(doc, row=None):
    _recalc_vat(doc)


@on_change(DOCTYPE, "vat_taxation")
def on_change_vat_taxation(doc, row=None):
    taxation = pricing._get(doc, "vat_taxation")
    if taxation == "not_taxable":
        rate = _exempt_vat_rate()
    elif taxation == "export":
        rate = _zero_vat_rate()
    else:
        rate = None
    for line in _rows(doc):
        if rate:
            pricing._set(line, "vat_rate", rate)
        else:
            item_rate = frappe.db.get_value("Item", pricing._get(line, "item"), "vat_rate")
            if item_rate:
                pricing._set(line, "vat_rate", item_rate)
    _recalc_vat(doc)


# ---------------------------------------------------------------- contract


def _price_type_of_user():
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, "sale_price_type")


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    contract = pricing._get(doc, "contract")
    values = {}
    if contract:
        meta = frappe.get_meta("Counterparty Contract")
        fields = ["settlement_currency"] + [f for f in ("price_type", "discount_type") if meta.has_field(f)]
        values = frappe.db.get_value("Counterparty Contract", contract, fields, as_dict=True) or {}
    # (1) the currency of the contract, then the behaviour of `currency`
    if values.get("settlement_currency"):
        pricing._set(doc, "currency", values["settlement_currency"])
        on_change_currency(doc)
    # (2) the price type of the contract, else of the user, else the constant; then the behaviour of `price_type`
    price_type = values.get("price_type") or _price_type_of_user() or _setting("default_sales_price_type")
    if price_type:
        pricing._set(doc, "price_type", price_type)
        on_change_price_type(doc)
    # (3) the discount type of the contract (may be empty); then the behaviour of `discount_type`
    pricing._set(doc, "discount_type", values.get("discount_type"))
    on_change_discount_type(doc)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "contract", message="Договір „{значення}“ не належить контрагенту та організації документа")
def contract_choice(doc, row=None):
    return {
        "counterparty": pricing._get(doc, "counterparty") or "",
        "organization": pricing._get(doc, "organization") or "",
        "contract_kind": CONTRACT_KIND,
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "price_type", message="Вид цін „{значення}“ не використовується для продажу")
def price_type_choice(doc, row=None):
    return {"for_sale": 1}


@choice(DOCTYPE, "discount_card")
def discount_card_choice(doc, row=None):
    return {"owner_counterparty": ["in", [pricing._get(doc, "counterparty") or "", ""]]}


@choice(DOCTYPE, "inventory.vat_rate", message="Для документа без ПДВ доступна лише ставка „Без ПДВ“")
def vat_rate_choice(doc, row=None):
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        return {"vat_kind": "exempt"}
    return {}


choice(DOCTYPE, "services.vat_rate", message="Для документа без ПДВ доступна лише ставка „Без ПДВ“")(vat_rate_choice)


# `currency`: records marked for deletion are excluded by the universal Link rule.


# ---------------------------------------------------------------- visibility and the reference line


def hidden_fields(doc):
    """Header fields hidden by the functional options (the columns of the rows by `vat_taxation`)."""
    hidden = set()
    if not _setting("use_contracts"):
        hidden.add("contract")
    if not _setting("use_multi_currency"):
        hidden.add("currency")
    if not _setting("use_discounts"):
        hidden.add("discount_type")
    if not _setting("use_discount_cards"):
        hidden.add("discount_card")
    if pricing._get(doc, "vat_taxation") == "not_taxable":
        hidden.update(
            f"{table}.{column}" for table in pricing.SALE_TABLES for column in ("vat_rate", "vat_amount", "total")
        )
    return hidden


def read_only_fields(doc):
    """`amount_includes_vat` is read-only unless the document is taxed with VAT."""
    return {"amount_includes_vat"} if pricing._get(doc, "vat_taxation") != "taxable" else set()


def prices_summary(doc):
    """The reference line «Ціни: {вид цін}, {валюта}, ПДВ {у сумі/зверху}»."""
    price_type = pricing._get(doc, "price_type")
    title = (frappe.db.get_value("Price Type", price_type, "title") if price_type else None) or price_type or "—"
    vat = "у сумі" if pricing._get(doc, "amount_includes_vat") else "зверху"
    return f"Ціни: {title}, {pricing._get(doc, 'currency') or '—'}, ПДВ {vat}"
