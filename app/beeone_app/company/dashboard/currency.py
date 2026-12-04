# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Display currency of the Manager Dashboard (docs/компанія/монітор-керівника.md, "Параметри › Валюта показу").

The widgets count in the accounting currency; `to_display` brings an amount to the display currency by the rate on
the end of the period. A missing rate is not an error: the widget keeps its original amounts and says so.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import formatdate, getdate

from beeone_app.company import currency_rates
from beeone_app.company.settings import get_setting, is_enabled

CENT = Decimal("0.01")

# Money keys (the widget card and its rows) that are brought to the display currency; counts and shares are not.
MONEY_KEYS = frozenset(
    {
        "value", "amount", "debt", "overdue", "advance", "revenue", "revenue_prev", "avg_check", "stock_cost",
        "no_move_cost", "remaining_amount", "overdue_amount", "income", "expense", "profit", "balance", "gap",
        "max_gap", "cash_balance", "receivable_balance", "receivable_overdue", "payable_balance", "payable_overdue",
    }
)
# `value` of these widgets is a count, not an amount
COUNT_VALUE_WIDGETS = frozenset({"orders", "cash_gaps"})
# Widget → date of the rate: the end of the period for the period widgets, today for the balance ones
PERIOD_WIDGETS = frozenset({"sales", "sales_trend", "income_expense", "cash_gaps"})


class MissingRate(Exception):
    def __init__(self, currency: str, on_date):
        self.currency = currency
        self.on_date = getdate(on_date)
        super().__init__(message(currency, self.on_date))


def message(currency: str, on_date) -> str:
    return _("Немає курсу валюти „{0}“ на {1}").format(currency, getdate(on_date).strftime("%d.%m.%Y"))


def _rate(currency: str, on_date) -> tuple[Decimal, Decimal]:
    found = currency_rates.get_rate(currency, on_date)
    if not found or not found["rate"]:
        raise MissingRate(currency, on_date)
    return Decimal(str(found["rate"])), Decimal(str(found["multiplicity"] or 1))


def to_display(amount, currency, display_currency, on_date) -> Decimal:
    """`amount` of `currency` in `display_currency` by the rate (and multiplicity) on `on_date`, rounded to 0.01.

    The same currency, or the multi-currency mode off, leaves the amount as it is. Raises `MissingRate`.
    """
    amount = Decimal(str(amount or 0))
    if not currency or not display_currency or currency == display_currency or not is_enabled("use_multi_currency"):
        return amount
    rate, multiplicity = _rate(currency, on_date)
    result = amount * rate / multiplicity
    target, target_multiplicity = _rate(display_currency, on_date)
    result = result * target_multiplicity / target
    return result.quantize(CENT, ROUND_HALF_UP)


def rate_date(widget_id: str, period_end, today):
    return getdate(period_end if widget_id in PERIOD_WIDGETS else today)


def _convert(node, widget_id: str, convert, top: bool = True):
    if isinstance(node, dict):
        result = {}
        for key, value in node.items():
            if key == "value" and top and widget_id in COUNT_VALUE_WIDGETS:
                result[key] = value
            elif key in MONEY_KEYS and isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
                result[key] = convert(value)
            elif key in ("indicators", "rows") or isinstance(value, (dict, list)):
                result[key] = _convert(value, widget_id, convert, False)
            else:
                result[key] = value
        return result
    if isinstance(node, list):
        return [_convert(item, widget_id, convert, False) for item in node]
    return node


def apply_display_currency(card: dict, params: dict, period_end, today) -> dict:
    """Bring the amounts of the widget card to `params["display_currency"]`; the card without data is left as it is."""
    display = (params or {}).get("display_currency")
    accounting = get_setting("accounting_currency")
    if not card or card.get("empty") or not display or display == accounting or not is_enabled("use_multi_currency"):
        return card
    on_date = rate_date(card.get("id"), period_end, today)
    try:
        converted = _convert(card, card.get("id"), lambda v: to_display(v, accounting, display, on_date))
    except MissingRate as error:
        # the amounts stay in their original currencies, each currency in a row of its own
        original = dict(card)
        original["message"] = message(error.currency, error.on_date)
        original["original_currency"] = accounting
        original["original_amounts"] = _original_amounts(card, accounting)
        return original
    converted["currency"] = display
    return converted


def _original_amounts(card: dict, accounting: str) -> list[dict]:
    rows = card.get("rows") or []
    by_currency: dict[str, Decimal] = {}
    for row in rows:
        if isinstance(row, dict) and row.get("currency") and row.get("amount_currency") is not None:
            by_currency[row["currency"]] = by_currency.get(row["currency"], Decimal(0)) + Decimal(str(row["amount_currency"]))
    if not by_currency and isinstance(card.get("value"), (int, float, Decimal)) and card.get("id") not in COUNT_VALUE_WIDGETS:
        by_currency[accounting] = Decimal(str(card["value"]))
    return [{"currency": c, "amount": a} for c, a in sorted(by_currency.items())]


def format_date(on_date) -> str:
    return formatdate(on_date)
