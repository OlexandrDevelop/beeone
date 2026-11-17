# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Other Expenses: the «Витрати» columns Сума, Ставка ПДВ, ПДВ, Всього and the document totals (FIN-404).

Source: docs/фінанси/інші-витрати.md (Підсумки документа; Алгоритми › А1; Поведінка полів › ТЧ Витрати, Шапка › Сума документа і ПДВ).
All amounts are rounded half-up to 0.01.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from hivefirm.core.forms import on_change, totals

DOCTYPE = "Other Expenses"
CENT = Decimal("0.01")


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _set(row, key, value):
    if isinstance(row, dict):
        row[key] = value
    else:
        setattr(row, key, value)


def _d(value):
    return Decimal(str(value or 0))


def _round(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _rate_percent(row) -> Decimal:
    """The percent of the row rate; an empty rate (non-payer), «Без ПДВ» and 0 % give 0."""
    rate = _get(row, "vat_rate")
    if not rate:
        return Decimal(0)
    kind, percent = frappe.db.get_value("VAT Rate", rate, ["vat_kind", "rate"]) or (None, 0)
    if kind and kind != "taxable":
        return Decimal(0)
    return max(_d(percent), Decimal(0))


def calc_amounts(amount, rate, includes_vat):
    """А1: (vat_amount, total) of a line."""
    amount = _round(_d(amount))
    if rate <= 0:
        return Decimal("0.00"), amount
    if includes_vat:
        return _round(amount * rate / (100 + rate)), amount
    vat = _round(amount * rate / 100)
    return vat, amount + vat


def row_net_amount(row, doc) -> float:
    """The amount without VAT (for the movements): `amount` for «без ПДВ», `amount − vat_amount` for «з ПДВ»."""
    amount = _d(_get(row, "amount"))
    if doc.get("amount_includes_vat"):
        amount -= _d(_get(row, "vat_amount"))
    return float(_round(amount))


def recalc_row(doc, row):
    if row is None:
        return
    vat, total = calc_amounts(_get(row, "amount"), _rate_percent(row), doc.get("amount_includes_vat"))
    _set(row, "vat_amount", float(vat))
    _set(row, "total", float(total))


def recalc_totals(doc):
    rows = doc.get("expenses") or []
    doc.document_amount = float(sum((_d(_get(r, "total")) for r in rows), Decimal(0)))
    doc.vat_total = float(sum((_d(_get(r, "vat_amount")) for r in rows), Decimal(0)))


@on_change(DOCTYPE, "expenses.amount")
def on_amount_change(doc, row=None):
    recalc_row(doc, row)
    recalc_totals(doc)


@on_change(DOCTYPE, "expenses.vat_rate")
def on_vat_rate_change(doc, row=None):
    recalc_row(doc, row)
    recalc_totals(doc)


@on_change(DOCTYPE, "expenses.vat_amount")
def on_vat_amount_change(doc, row=None):
    """Read-only: a typed value is put back."""
    recalc_row(doc, row)
    recalc_totals(doc)


@on_change(DOCTYPE, "expenses.total")
def on_total_change(doc, row=None):
    """Read-only: a typed value is put back; the document amount follows."""
    recalc_row(doc, row)
    recalc_totals(doc)


@on_change(DOCTYPE, "amount_includes_vat")
def on_includes_vat_change(doc, row=None):
    for line in doc.get("expenses") or []:
        recalc_row(doc, line)
    recalc_totals(doc)


@totals(DOCTYPE)
def calc_totals(doc):
    """On every change of the rows and before saving (API and import too): rows by А1, then the sums."""
    for line in doc.get("expenses") or []:
        recalc_row(doc, line)
    recalc_totals(doc)
