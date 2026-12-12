# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Depreciation: behavior of the table «Майно» and the algorithms А1-А2 (MAI-011).

Source: docs/майно/нарахування-амортизації.md (Алгоритми А1-А2; Поведінка полів › ТЧ Майно).
The rows are built from the register «Майно» at the beginning of the month, never from a manual total.
Header behavior (MAI-006 follow-ups), checks (MAI-012) and posting (MAI-013) are not here.
"""

import frappe
from frappe import _
from frappe.utils import add_months

from beeone_app.assets.doctype.depreciation.depreciation import (
    TABLE,
    asset_balance,
    asset_row,
    calculate_amount,
    candidate_assets,
    commissioning_date,
    money,
    months_between,
    month_start,
    parameters,
    term_start,
    year_start_accumulated,
)
from beeone_app.core.forms import confirm, on_change

DOCTYPE = "Depreciation"
REFILL_QUESTION = "Перезаповнити таблицю «Майно»?"

# values taken from the register and the parameters when the asset is chosen
ROW_FIELDS = (
    "department", "depreciation_method", "cost", "accumulated_before", "residual_before",
    "production_volume", "amount", "income_expense_item", "business_line",
)


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _number_rows(doc):
    for number, row in enumerate(_rows(doc), 1):
        row.idx = number


def fill_assets(doc, confirmed=None):
    """Command «Заповнити»: all assets of the organization that pass А1 for `period_month`, in the order of the catalog code."""
    from beeone_app.core import forms

    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if not isinstance(doc, frappe.model.document.Document):
        doc = frappe.get_doc(doc)
    if isinstance(confirmed, str):
        confirmed = frappe.parse_json(confirmed)
    previous = forms._CONFIRMED_CONTEXT
    forms._CONFIRMED_CONTEXT = confirmed or []
    try:
        if doc.get(TABLE):
            confirm(REFILL_QUESTION, key="refill_assets")
    finally:
        forms._CONFIRMED_CONTEXT = previous

    doc.set(TABLE, [])
    if doc.get("organization") and doc.get("period_month"):
        period = month_start(doc.period_month)
        for asset in candidate_assets(doc.organization, period):
            values = asset_row(doc.organization, asset, period)
            if values:
                doc.append(TABLE, values)
    _number_rows(doc)
    return doc


fill_assets = frappe.whitelist()(fill_assets)


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "assets.asset")
def on_change_asset(doc, row=None):
    if row is None or not row.get("asset"):
        return
    if not doc.get("organization") or not doc.get("period_month"):
        return
    # the asset must be in use, have parameters for the month and not repeat in the document
    values = asset_row(doc.organization, row.asset, doc.period_month)
    if values is None:
        frappe.throw(_("Актив „{0}“ не амортизується / не в експлуатації").format(row.asset))
    if any(other is not row and other.get("asset") == row.asset for other in _rows(doc)):
        frappe.throw(_("Актив „{0}“ вже є в документі").format(row.asset))
    for field in ROW_FIELDS:
        row.set(field, values[field])
    _number_rows(doc)


def _recalc_amount(doc, row):
    """А2 for the row with its own `cost`, `accumulated_before` and `production_volume`."""
    if not (doc.get("organization") and doc.get("period_month") and row.get("asset")):
        return
    period = month_start(doc.period_month)
    values = asset_row(doc.organization, row.asset, period, row.get("production_volume"), check=False)
    params = parameters(doc.organization, row.asset, period)
    cost, accumulated = money(row.get("cost")), money(row.get("accumulated_before"))
    row.residual_before = float(cost - accumulated)
    commissioned = commissioning_date(doc.organization, row.asset, period)
    method = row.get("depreciation_method") or values["depreciation_method"]
    first = month_start(commissioned) if commissioned else period
    if commissioned and method != "once_50_50":
        first = add_months(first, 1)
    start_residual = None
    restarted = term_start(doc.organization, row.asset, period)
    if restarted and restarted > first:
        first = restarted
        before_cost, before_accumulated = asset_balance(doc.organization, row.asset, restarted)
        start_residual = before_cost - before_accumulated
    row.amount = float(
        calculate_amount(
            method,
            cost,
            accumulated,
            params.get("liquidation_value"),
            params.get("useful_life_months"),
            max(months_between(first, period), 0),
            year_start_accumulated(doc.organization, row.asset, period, accumulated),
            row.get("production_volume"),
            params.get("production_volume_total") or 0,
            start_residual,
        )
    )


@on_change(DOCTYPE, "assets.depreciation_method")
def on_change_method(doc, row=None):
    if row is None:
        return
    params = parameters(doc.get("organization"), row.get("asset"), month_start(doc.period_month)) if row.get("asset") and doc.get("period_month") else {}
    if params.get("depreciation_method") and row.get("depreciation_method") != params["depreciation_method"]:
        frappe.msgprint(_("Метод відрізняється від параметрів активу"), indicator="orange")
    _recalc_amount(doc, row)


@on_change(DOCTYPE, "assets.cost")
def on_change_cost(doc, row=None):
    if row is not None:
        _recalc_amount(doc, row)


@on_change(DOCTYPE, "assets.accumulated_before")
def on_change_accumulated(doc, row=None):
    if row is not None:
        _recalc_amount(doc, row)


@on_change(DOCTYPE, "assets.production_volume")
def on_change_production_volume(doc, row=None):
    if row is not None:
        _recalc_amount(doc, row)
