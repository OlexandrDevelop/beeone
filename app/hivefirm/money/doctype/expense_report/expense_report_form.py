# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Expense Report: the «Запаси» columns Сума, Ставка ПДВ, ПДВ, Всього, Постачальник, Документ постачальника (GRO-183);
the «Витрати» table: article, description, business line, amount, VAT, total (GRO-184);
the «Авансові платежі» table: issue document, balance, covered amount and the command «Заповнити за авансами» (GRO-186).

Source: docs/гроші/авансовий-звіт.md (Алгоритми › А2, А3; Поведінка полів › ТЧ Запаси, ТЧ Витрати, ТЧ Авансові платежі).
"""

import frappe

from hivefirm.core import forms
from hivefirm.core.forms import on_change
from hivefirm.money.algorithms_expense_report import calc_line, price_from_amount, round_price

DOCTYPE = "Expense Report"


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _set(row, key, value):
    if isinstance(row, dict):
        row[key] = value
    else:
        setattr(row, key, value)


def _vat_payer(doc) -> bool:
    organization = doc.get("organization")
    if not organization:
        return False
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    return bool(
        frappe.db.get_value(
            "Accounting Policy",
            {"organization": organization, "valid_from": ["<=", date]},
            "vat_payer",
            order_by="valid_from desc",
        )
    )


def _rate_percent(row) -> float:
    rate = _get(row, "vat_rate")
    return frappe.db.get_value("VAT Rate", rate, "rate") or 0 if rate else 0


def _rows_total(doc) -> float:
    total = sum(_money(_get(r, "total")) for r in doc.get("inventory") or [])
    total += sum(_money(_get(r, "total")) for r in doc.get("expenses") or [])
    total += sum(_money(_get(r, "payment_amount")) for r in doc.get("supplier_payments") or [])
    return round(total, 2)


def recalc_spent_total(doc):
    """`spent_total` = Σ of the spending tables; the advance balance follows."""
    doc.spent_total = _rows_total(doc)
    doc.balance_total = round(_money(doc.get("advance_total")) - doc.spent_total, 2)


def _store(row, amount, vat, total):
    _set(row, "amount", float(amount))
    _set(row, "vat_amount", float(vat))
    _set(row, "total", float(total))


def recalc_row(doc, row, vat_payer=None):
    """А2 from qty × price; the price is kept with two places."""
    if row is None:
        return
    price = round_price(_get(row, "price"))
    _set(row, "price", float(price))
    payer = _vat_payer(doc) if vat_payer is None else vat_payer
    _store(row, *calc_line((_get(row, "qty"), price), _rate_percent(row), doc.get("amount_includes_vat"), True, payer))
    recalc_spent_total(doc)


def recalc_vat(doc, row):
    """Recalculates `vat_amount` and `total` from the current `amount` (it is the base, as typed)."""
    if row is None:
        return
    payer = _vat_payer(doc)
    _store(
        row,
        *calc_line(_get(row, "amount"), _rate_percent(row), doc.get("amount_includes_vat"), False, payer),
    )
    recalc_spent_total(doc)


def _factor(item, uom) -> float:
    """Coefficient of the unit to the main unit of the item (1 for the main unit)."""
    if not item or not uom or uom == frappe.db.get_value("Item", item, "stock_uom"):
        return 1.0
    factor = frappe.db.get_value("Item UOM", {"item": item, "uom": uom, "disabled": 0}, "conversion_factor")
    return float(factor or 1)


def _purchase_price(doc, row) -> float:
    """Purchase price of the row by `default_purchase_price_type` in the unit of the row; 0 when the register has none."""
    from hivefirm.company.settings import get_setting
    from hivefirm.sales.doctype.customer_order.pricing import _register_price

    price_type = get_setting("default_purchase_price_type")
    item = _get(row, "item")
    if not (price_type and item):
        return 0.0
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    price = _register_price(price_type, item, _get(row, "item_variant"), date)
    if price is None:
        return 0.0
    return float(round_price(float(price) * _factor(item, _get(row, "uom"))))


@on_change(DOCTYPE, "inventory.idx")
def on_idx_change(doc, row=None):
    """Read-only: the number is the position of the row."""
    for number, line in enumerate(doc.get("inventory") or [], 1):
        _set(line, "idx", number)


@on_change(DOCTYPE, "inventory.qty")
def on_qty_change(doc, row=None):
    if row is not None and _get(row, "qty") in (None, ""):
        _set(row, "qty", 1)
    recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.price")
def on_price_change(doc, row=None):
    if row is not None and _get(row, "price") in (None, ""):
        _set(row, "price", 0)
    recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.item_variant")
def on_item_variant_change(doc, row=None):
    """The price of the characteristic, when the register has it."""
    if row is None:
        return
    _set(row, "price", _purchase_price(doc, row))
    recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.uom")
def on_uom_change(doc, row=None):
    """The price is converted to the new unit: price × factor(new) / factor(old); then the amount."""
    if row is None:
        return
    item = _get(row, "item")
    old = _get(row, "_previous_uom")
    new = _get(row, "uom")
    if item and new:
        before = _factor(item, old) if old else None
        if before is None:
            # the previous unit is unknown: the register price is taken in the new unit
            _set(row, "price", _purchase_price(doc, row))
        else:
            _set(row, "price", float(round_price(float(_get(row, "price") or 0) * _factor(item, new) / before)))
    _set(row, "_previous_uom", new)
    recalc_row(doc, row)


@on_change(DOCTYPE, "inventory.amount")
def on_amount_change(doc, row=None):
    """A manual amount sets the price (amount / qty, 0.01) and recalculates VAT and the total."""
    if row is None:
        return
    amount = _get(row, "amount") or 0
    if amount < 0:
        amount = 0
    price = price_from_amount(amount, _get(row, "qty"))
    if price is not None:
        _set(row, "price", float(price))
    _set(row, "amount", float(amount))
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.vat_rate")
def on_vat_rate_change(doc, row=None):
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.vat_amount")
def on_vat_amount_change(doc, row=None):
    """Read-only: a typed value is put back."""
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.total")
def on_total_change(doc, row=None):
    """Read-only: a typed value is put back."""
    recalc_vat(doc, row)


@on_change(DOCTYPE, "inventory.item")
def on_item_change(doc, row=None):
    """uom = main unit, VAT rate of the item (for a VAT payer), purchase price, empty variant; the row is recalculated."""
    if row is None:
        return
    item = _get(row, "item")
    values = frappe.db.get_value("Item", item, ["vat_rate", "stock_uom"], as_dict=True) if item else None
    rate = values.vat_rate if values else None
    _set(row, "vat_rate", rate if rate and _vat_payer(doc) else None)
    _set(row, "item_variant", None)
    _set(row, "uom", values.stock_uom if values else None)
    _set(row, "_previous_uom", _get(row, "uom"))
    if not _get(row, "qty"):
        _set(row, "qty", 1)
    _set(row, "price", _purchase_price(doc, row) if item else 0)
    recalc_row(doc, row)


@on_change(DOCTYPE, "amount_includes_vat")
def on_includes_vat_change(doc, row=None):
    payer = _vat_payer(doc)
    for line in doc.get("inventory") or []:
        recalc_row(doc, line, payer)


# ---------------------------------------------------------------- expenses (GRO-184, А2)

EXPENSES = "expenses"


def _setting(name):
    from hivefirm.company.settings import DOCTYPE as SETTINGS, get_setting

    if not frappe.get_meta(SETTINGS).has_field(name):
        return None
    return get_setting(name)


def _item_title(item):
    return frappe.db.get_value("Income Expense Item", item, "title") if item else None


def fill_new_expense_rows(doc):
    """A new row (without an article) gets the predefined article «Інші витрати», the main business line,
    the default VAT rate (for a payer) and `amount = 0`; `idx` is renumbered 1…N."""
    payer = None
    for number, row in enumerate(doc.get(EXPENSES) or [], 1):
        _set(row, "idx", number)
        if _get(row, "income_expense_item"):
            continue
        item = frappe.db.get_value("Income Expense Item", {"predefined_id": "other_expenses"}, "name")
        if not item:
            continue
        _set(row, "income_expense_item", item)
        if not _get(row, "business_line"):
            _set(row, "business_line", _setting("default_business_line"))
        if not _get(row, "vat_rate"):
            payer = _vat_payer(doc) if payer is None else payer
            _set(row, "vat_rate", _setting("default_vat_rate") if payer else None)
        if _get(row, "amount") is None:
            _set(row, "amount", 0)


@forms.totals(DOCTYPE)
def calc_expense_defaults(doc):
    fill_new_expense_rows(doc)


@on_change(DOCTYPE, "expenses.idx")
def on_expense_idx_change(doc, row=None):
    """Read-only: the numbering is put back to 1…N."""
    for number, line in enumerate(doc.get(EXPENSES) or [], 1):
        _set(line, "idx", number)


@on_change(DOCTYPE, "expenses.income_expense_item")
def on_expense_item_change(doc, row=None):
    """The title of the article goes to an empty description; a filled one stays."""
    if row is None:
        return
    item = _get(row, "income_expense_item")
    if item and not _get(row, "description"):
        _set(row, "description", _item_title(item))


@on_change(DOCTYPE, "expenses.description")
def on_expense_description_change(doc, row=None):
    """No effect on the other columns."""


@on_change(DOCTYPE, "expenses.business_line")
def on_expense_business_line_change(doc, row=None):
    """No effect on the other columns."""


@on_change(DOCTYPE, "expenses.amount")
def on_expense_amount_change(doc, row=None):
    """The typed amount is the base of А2 (with «Сума включає ПДВ» it is «Всього»); VAT, total and `spent_total` follow."""
    if row is None:
        return
    amount = _get(row, "amount") or 0
    _set(row, "amount", float(max(amount, 0)))
    recalc_vat(doc, row)


@on_change(DOCTYPE, "expenses.vat_rate")
def on_expense_vat_rate_change(doc, row=None):
    recalc_vat(doc, row)


@on_change(DOCTYPE, "expenses.vat_amount")
def on_expense_vat_amount_change(doc, row=None):
    """Read-only: a typed value is put back."""
    recalc_vat(doc, row)


@on_change(DOCTYPE, "expenses.total")
def on_expense_total_change(doc, row=None):
    """Read-only: a typed value is put back; `spent_total` follows."""
    recalc_vat(doc, row)


@on_change(DOCTYPE, "expenses.supplier")
def on_expense_supplier_change(doc, row=None):
    """No effect on the other columns."""


@on_change(DOCTYPE, "expenses.supplier_document")
def on_expense_supplier_document_change(doc, row=None):
    """No effect on the other columns."""


def expense_visible_fields(doc):
    """The hidden columns of a row: the VAT rate and amount for a non-payer."""
    return set() if _vat_payer(doc) else {"vat_rate", "vat_amount"}


# ---------------------------------------------------------------- advance payments (GRO-186, А3)

ADVANCES = "advance_payments"
ISSUE_TYPES = ("Cash Payment", "Bank Payment", "Opening Balance Entry")
REFILL_QUESTION = "Перезаповнити авансові платежі?"


def _money(value) -> float:
    return round(float(value or 0), 2)


def _spent_total(doc) -> float:
    """`spent_total` of the document; when it is not counted yet, the sum of the rows of the spending tables."""
    stored = _money(doc.get("spent_total"))
    if stored:
        return stored
    return _rows_total(doc)


def _covered(doc, skip=None) -> float:
    return round(sum(_money(_get(r, "covered_amount")) for r in doc.get(ADVANCES) or [] if r is not skip), 2)


def _need(doc, skip=None) -> float:
    """«Потрібно покрити»: what is spent minus what the other rows already close (not below zero)."""
    return max(round(_spent_total(doc) - _covered(doc, skip), 2), 0.0)


def issue_balances(doc) -> list[dict]:
    """Open advances of the advance holder: balance > 0 by the settlement document on the date of `doc`, oldest first.

    The key is (organization, holder, currency) of the register «Розрахунки з підзвітними особами»;
    the movements of the report itself are left out.
    """
    if not (doc.get("organization") and doc.get("advance_holder") and doc.get("currency")):
        return []
    date = str(doc.get("posting_date") or frappe.utils.today())[:10]
    rows = frappe.db.sql(
        """select settlement_document_type, settlement_document,
            sum(amount_currency) as balance, min(posting_date) as issued_on, min(posting_time) as issued_at
        from `tabAdvance Holder Settlements`
        where organization = %(organization)s and employee = %(holder)s and currency = %(currency)s
            and posting_date <= %(date)s
            and not (registrar_type = 'Expense Report' and registrar = %(own)s)
        group by settlement_document_type, settlement_document
        having sum(amount_currency) > 0
        order by issued_on, issued_at, settlement_document""",
        {
            "organization": doc.get("organization"),
            "holder": doc.get("advance_holder"),
            "currency": doc.get("currency"),
            "date": date,
            "own": doc.get("name") or "",
        },
        as_dict=True,
    )
    return [r for r in rows if r.settlement_document]


def _balance_of(doc, issue_document, issue_type=None):
    for row in issue_balances(doc):
        if row.settlement_document == issue_document and (not issue_type or row.settlement_document_type == issue_type):
            return _money(row.balance), row.settlement_document_type
    return 0.0, issue_type


def recalc_advance_totals(doc):
    """`advance_total = Σ covered_amount`, `balance_total = advance_total − spent_total`."""
    advance_total = _covered(doc)
    doc.advance_total = advance_total
    doc.balance_total = round(advance_total - _spent_total(doc), 2)


def fill_advances(doc, confirmed=None):
    """Command «Заповнити за авансами» (А3): the open advances, oldest first, each closed by min(balance; still needed).

    Without spending the whole balance is closed; rows with zero cover are not added. A non-empty table asks
    «Перезаповнити авансові платежі?» before it is rebuilt.
    """
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if not isinstance(doc, frappe.model.document.Document):
        doc = frappe.get_doc(doc)
    if isinstance(confirmed, str):
        confirmed = frappe.parse_json(confirmed)
    previous = forms._CONFIRMED_CONTEXT
    forms._CONFIRMED_CONTEXT = confirmed or []
    try:
        if doc.get(ADVANCES):
            forms.confirm(REFILL_QUESTION, key="refill_advance_payments")
    finally:
        forms._CONFIRMED_CONTEXT = previous

    balances = issue_balances(doc)
    spent = _spent_total(doc)
    doc.set(ADVANCES, [])
    closed = 0.0
    for entry in balances:
        balance = _money(entry.balance)
        covered = balance if not spent else min(balance, round(spent - closed, 2))
        if covered <= 0:
            continue
        doc.append(
            ADVANCES,
            {
                "issue_document_type": entry.settlement_document_type,
                "issue_document": entry.settlement_document,
                "balance_before": balance,
                "covered_amount": covered,
            },
        )
        closed = round(closed + covered, 2)
    for number, row in enumerate(doc.get(ADVANCES), 1):
        row.idx = number
    recalc_advance_totals(doc)
    return doc


frappe.whitelist()(fill_advances)


@on_change(DOCTYPE, "advance_payments.issue_document")
def on_issue_document_change(doc, row=None):
    """The balance of the issue document on the date of the report; `covered_amount = min(balance; still needed)`."""
    if row is None:
        return
    balance, issue_type = _balance_of(doc, _get(row, "issue_document"), _get(row, "issue_document_type"))
    if issue_type:
        _set(row, "issue_document_type", issue_type)
    _set(row, "balance_before", balance)
    _set(row, "covered_amount", min(balance, _need(doc, skip=row)))
    recalc_advance_totals(doc)


@on_change(DOCTYPE, "advance_payments.balance_before")
def on_balance_before_change(doc, row=None):
    """Read-only: a typed value is put back to the balance of the issue document."""
    if row is None or not _get(row, "issue_document"):
        return
    balance, _type = _balance_of(doc, _get(row, "issue_document"), _get(row, "issue_document_type"))
    _set(row, "balance_before", balance)


@on_change(DOCTYPE, "advance_payments.covered_amount")
def on_covered_amount_change(doc, row=None):
    recalc_advance_totals(doc)
