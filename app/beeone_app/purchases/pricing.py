# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Purchases: price of a purchase row (А1з), amounts of a row (А2з), refill of prices (А3з), payment calendar (А4з), totals.

Source of truth: docs/закупівлі/замовлення-постачальнику.md («Підсумки документа», «Алгоритми» А1з–А4з); the same
algorithms serve the Purchase Receipt (docs/закупівлі/прибуткова-накладна.md) and the Landed Cost. Money is counted in
Decimal and rounded to 2 places half-up only where the docs say so; the helpers of the sales pricing are reused.
"""

from decimal import Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing as sales_pricing

_get = sales_pricing._get
_set = sales_pricing._set
_dec = sales_pricing._dec
_round2 = sales_pricing._round2
_vat_rate = sales_pricing._vat_rate

HUNDRED = Decimal(100)
TABLE = "inventory"


def _date(doc) -> str:
    return str(_get(doc, "posting_date") or frappe.utils.today())[:10]


# ---------------------------------------------------------------- А1з


def _register_price(price_type, item, item_variant, date):
    """Price per base unit of the last record of «Ціни номенклатури контрагентів» on the date; None when not set."""
    for variant in (item_variant, None) if item_variant else (None,):
        found = frappe.get_all(
            "Counterparty Item Price",
            filters={
                "counterparty_price_type": price_type,
                "item": item,
                "item_variant": variant or ["is", "not set"],
                "period": ["<=", f"{date} 23:59:59.999999"],
            },
            fields=["price", "conversion_factor"],
            order_by="period desc, creation desc",
            limit=1,
        )
        if found:
            return _dec(found[0].price) / (_dec(found[0].conversion_factor) or Decimal(1))
    return None


def last_purchase_price(doc, row):
    """Step 2: price per base unit, document currency, without VAT, of the last purchase of the item from the supplier
    before the date (`amount / qty` of the last document of the register «Закупівлі»); None when there is none."""
    item = _get(row, "item")
    counterparty = _get(doc, "counterparty")
    if not item or not counterparty:
        return None
    filters = {
        "counterparty": counterparty,
        "item": item,
        "direction": "receipt",
        "qty": [">", 0],
        "posting_date": ["<=", _date(doc)],
    }
    variant = _get(row, "item_variant")
    if variant:
        filters["item_variant"] = variant
    own = _get(doc, "name")
    if own:
        filters["registrar"] = ["!=", own]
    found = frappe.get_all(
        "Purchases Register",
        filters=filters,
        fields=["amount", "qty", "amount_currency", "currency"],
        order_by="posting_date desc, posting_time desc, creation desc",
        limit=1,
    )
    if not found:
        return None
    entry = found[0]
    qty = _dec(entry.qty)
    if not qty:
        return None
    if entry.currency and entry.currency == _get(doc, "currency") and _dec(entry.amount_currency):
        return _dec(entry.amount_currency) / qty
    # another currency: the accounting amount in the currency of the document by its rate
    rate = _dec(_get(doc, "exchange_rate", 1)) or Decimal(1)
    multiplicity = _dec(_get(doc, "exchange_multiplicity", 1)) or Decimal(1)
    return _dec(entry.amount) / qty / (rate / multiplicity)


def price_for_row(doc, row):
    """А1з: (price of the row in the unit and currency of the row, warning or None).

    1. the slice of «Ціни номенклатури контрагентів» (the variant, then without it); 2. the last purchase price of the
    supplier; otherwise 0 (not an error); 3. per unit of the row; 4. the currency; 5. VAT; 6. rounding half up.
    """
    item = _get(row, "item")
    if not item:
        return 0.0, None
    date = _date(doc)
    price_type = _get(doc, "counterparty_price_type")
    price = _register_price(price_type, item, _get(row, "item_variant"), date) if price_type else None
    includes_vat = None
    if price is not None:
        type_currency, includes_vat = frappe.db.get_value(
            "Counterparty Price Type", price_type, ["currency", "amount_includes_vat"]
        )
        currency = _get(doc, "currency")
        if currency and type_currency and type_currency != currency:
            type_rate, type_multiplicity = sales_pricing._currency_rate(type_currency, date)
            rate = _dec(_get(doc, "exchange_rate", 1)) or Decimal(1)
            multiplicity = _dec(_get(doc, "exchange_multiplicity", 1)) or Decimal(1)
            price = price * (type_rate / type_multiplicity) / (rate / multiplicity)
    else:
        price = last_purchase_price(doc, row)
        includes_vat = False  # the register of purchases keeps the amount without VAT
    if price is None:
        return 0.0, None
    price *= _dec(_get(row, "conversion_factor", 1)) or Decimal(1)
    if _get(doc, "vat_taxation", "taxable") == "taxable" and bool(includes_vat) != bool(_get(doc, "amount_includes_vat", 0)):
        factor = 1 + _vat_rate(row) / HUNDRED
        price = price / factor if includes_vat else price * factor
    return float(_round2(price)), None


# ---------------------------------------------------------------- А2з


def count_vat(doc, row):
    """VAT and total of the row from `amount` (А2з): with «ціна включає ПДВ» the VAT is inside the amount."""
    amount = _dec(_get(row, "amount"))
    rate = _vat_rate(row)
    if _get(doc, "vat_taxation", "taxable") != "taxable":
        vat_amount, total = Decimal(0), amount
    elif _get(doc, "amount_includes_vat", 0):
        vat_amount, total = _round2(amount * rate / (HUNDRED + rate)), amount
    else:
        vat_amount = _round2(amount * rate / HUNDRED)
        total = amount + vat_amount
    _set(row, "vat_amount", float(vat_amount))
    _set(row, "total", float(total))


def sync_row(doc, row):
    """Server recount before saving: a VAT that differs from А2з by more than a cent is replaced (a cent is a manual
    rounding correction), the total follows the amount and the VAT."""
    manual = _dec(_get(row, "vat_amount"))
    count_vat(doc, row)
    if abs(manual - _dec(_get(row, "vat_amount"))) <= HUNDRED / 10000:
        _set(row, "vat_amount", float(manual))
        recalc_from_vat_amount_total(doc, row)


def recalc_from_vat_amount_total(doc, row):
    amount, vat = _dec(_get(row, "amount")), _dec(_get(row, "vat_amount"))
    _set(row, "total", float(amount if _get(doc, "amount_includes_vat", 0) and _get(doc, "vat_taxation", "taxable") == "taxable" else amount + vat))


def recalc_row(doc, row):
    """А2з: `amount = round(qty × price, 2)`, then VAT and total."""
    _set(row, "amount", float(_round2(_dec(_get(row, "qty")) * _dec(_get(row, "price")))))
    count_vat(doc, row)


def recalc_from_amount(doc, row):
    """Manual `amount`: `price = round(amount / qty, 2)` (the price stays at `qty` = 0), then VAT and total."""
    qty = _dec(_get(row, "qty"))
    if qty:
        _set(row, "price", float(_round2(_dec(_get(row, "amount")) / qty)))
    count_vat(doc, row)


def recalc_from_vat_amount(doc, row):
    """Manual `vat_amount` (rounding correction): only `total` follows, and only when the VAT is not inside the amount."""
    if not _get(doc, "amount_includes_vat", 0):
        _set(row, "total", float(_dec(_get(row, "amount")) + _dec(_get(row, "vat_amount"))))


# ---------------------------------------------------------------- А3з, totals


def refill_prices(doc, table=TABLE, skip=None):
    """А3з: А1з then А2з for the rows of the table (a manual price too), then the totals. `skip(row)` keeps a row as it is
    (a row of an order basis keeps the price of the order row)."""
    for row in _get(doc, table, []) or []:
        if skip and skip(row):
            continue
        price, _warning = price_for_row(doc, row)
        _set(row, "price", price)
        recalc_row(doc, row)
    recalc_totals(doc)


def renumber(doc, tables=(TABLE,)):
    for table in tables:
        for idx, row in enumerate(_get(doc, table, []) or [], start=1):
            _set(row, "idx", idx)


def recalc_totals(doc, tables=(TABLE,)):
    """`document_amount` = Σ `total`, `vat_amount` = Σ `vat_amount` of the rows of the tables; then А4з when the document has a calendar."""
    rows = [row for table in tables for row in _get(doc, table, []) or []]
    _set(doc, "document_amount", float(sum((_dec(_get(row, "total")) for row in rows), Decimal(0))))
    _set(doc, "vat_amount", float(sum((_dec(_get(row, "vat_amount")) for row in rows), Decimal(0))))
    if _get(doc, "use_payment_calendar"):
        recalc_calendar(doc)


# ---------------------------------------------------------------- А4з


CALENDAR = "payment_calendar"


def _calendar_rows(doc):
    return list(_get(doc, CALENDAR, []) or [])


def _vat_of_percent(doc, percent):
    return _round2(_dec(_get(doc, "vat_amount")) * percent / HUNDRED)


def first_payment_date(doc):
    """`receipt_date` + `payment_term_days` of the contract, else the date of the document."""
    from datetime import timedelta

    from frappe.utils import getdate

    base = _get(doc, "receipt_date") or _get(doc, "posting_date")
    if not base:
        return None
    days = int(frappe.db.get_value("Counterparty Contract", _get(doc, "contract"), "payment_term_days") or 0) if _get(
        doc, "contract"
    ) else 0
    return getdate(base) + timedelta(days=days)


def fill_new_rows(doc):
    """A row without a date or a percent: the date of the previous row (the first: `first_payment_date`), the percent 100 − Σ others."""
    rows = _calendar_rows(doc)
    for no, row in enumerate(rows):
        if not _get(row, "payment_date"):
            previous = _get(rows[no - 1], "payment_date") if no else None
            _set(row, "payment_date", previous or first_payment_date(doc))
        if _get(row, "payment_percent") is None:
            others = sum((_dec(_get(other, "payment_percent")) for other in rows if other is not row), Decimal(0))
            _set(row, "payment_percent", float(max(HUNDRED - others, Decimal(0))))


def recalc_calendar(doc):
    """А4з: `payment_amount = round(document_amount × payment_percent / 100, 2)`; the rounding difference goes to the last row."""
    if not _get(doc, "use_payment_calendar"):
        return
    fill_new_rows(doc)
    rows = _calendar_rows(doc)
    if not rows:
        return
    document_amount = _dec(_get(doc, "document_amount"))
    vat_amount = _dec(_get(doc, "vat_amount"))
    paid = paid_vat = Decimal(0)
    for row in rows:
        percent = _dec(_get(row, "payment_percent"))
        amount = _round2(document_amount * percent / HUNDRED)
        vat = _vat_of_percent(doc, percent)
        paid += amount
        paid_vat += vat
        _set(row, "payment_amount", float(amount))
        _set(row, "payment_vat_amount", float(vat))
    if sum((_dec(_get(row, "payment_percent")) for row in rows), Decimal(0)) == HUNDRED:
        last = rows[-1]
        _set(last, "payment_amount", float(_dec(_get(last, "payment_amount")) + document_amount - paid))
        _set(last, "payment_vat_amount", float(_dec(_get(last, "payment_vat_amount")) + vat_amount - paid_vat))


def enable_calendar(doc):
    """Turning the calendar on: one row — the first payment date, 100 %, then А4з."""
    if _calendar_rows(doc):
        return
    if isinstance(doc, dict):
        doc.setdefault(CALENDAR, []).append({"payment_date": first_payment_date(doc), "payment_percent": 100})
    else:
        doc.append(CALENDAR, {"payment_date": first_payment_date(doc), "payment_percent": 100})
    recalc_calendar(doc)
