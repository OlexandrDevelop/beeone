# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Buying and selling of currency through 334 «Грошові кошти в дорозі в іноземній валюті» (T-2824).

Source of truth: docs/бухоблік/проводки-документів.md (СР-6, СР-6б, СР-6в, НР-7, НР-7б, НР-7в).

The operation passes through 334: the outgoing leg Дт 334 Кт bank account (311 / 312) and the incoming leg Дт bank account
Кт 334, both valued at the NBU rate of the day of the document (the accounting currency — as it is). The difference of the
two legs — the commercial rate against the NBU rate — is the result of the purchase or sale: a gain Дт 334 Кт 711, a loss
Дт 942 Кт 334. The currency of 334 is the currency of the outgoing leg (the incoming leg credits it with the same currency
amount), so that 334 has no balance, neither in the hryvnia nor in the currency, after the operation.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.ledger.postings import common as c

TRANSIT = "334"
GAIN, LOSS = "711", "942"
CENT = Decimal("0.01")


def nbu_value(currency, amount, on_date) -> Decimal:
    """``amount`` of ``currency`` in the accounting currency at the NBU rate of ``on_date``."""
    amount = c.d(amount)
    if not c.is_foreign(currency):
        return amount.quantize(CENT, rounding=ROUND_HALF_UP)
    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate

    found = get_rate(currency, on_date)
    if not found:
        frappe.throw(f"Не задано курс валюти {currency} на {str(on_date)[:10]}")
    return (amount * c.d(found[0]) / (c.d(found[1]) or 1)).quantize(CENT, rounding=ROUND_HALF_UP)


def bank_leg(account_name, currency, amount, cash_flow_item) -> dict:
    """The bank account of a leg: 311 / 312 by the currency, the subconto and the currency amount."""
    code = c.bank_account_code(currency)
    return {
        "account": code,
        "subconto": c.lenient(code, bank_account=account_name, cash_flow_item=cash_flow_item),
        "currency": currency if c.is_foreign(currency) else None,
        "currency_amount": c.d(amount),
    }


def _transit_subconto(cash_flow_item) -> dict:
    return c.lenient(TRANSIT, cash_flow_item=cash_flow_item)


def out_entry(out: dict, value: Decimal, cash_flow_item) -> dict:
    """Дт 334 Кт the bank account of the outgoing leg."""
    entry = {
        "dr": TRANSIT,
        "dr_subconto": _transit_subconto(cash_flow_item),
        "cr": out["account"],
        "cr_subconto": out["subconto"],
        "amount": value,
        "content": "Перерахування на купівлю / продаж валюти",
    }
    if out["currency"]:
        c.add_currency(entry, "dr", out["currency"], out["currency_amount"])
        c.add_currency(entry, "cr", out["currency"], out["currency_amount"])
    return entry


def in_entry(inn: dict, out: dict, value: Decimal, cash_flow_item) -> dict:
    """Дт the bank account of the incoming leg Кт 334; 334 is credited in the currency of the outgoing leg."""
    entry = {
        "dr": inn["account"],
        "dr_subconto": inn["subconto"],
        "cr": TRANSIT,
        "cr_subconto": _transit_subconto(cash_flow_item),
        "amount": value,
        "content": "Зарахування від купівлі / продажу валюти",
    }
    if inn["currency"]:
        c.add_currency(entry, "dr", inn["currency"], inn["currency_amount"])
    if out["currency"]:
        c.add_currency(entry, "cr", out["currency"], out["currency_amount"])
    return entry


def difference_entry(out: dict, out_value: Decimal, in_value: Decimal, cash_flow_item) -> dict | None:
    """The result of the operation: the incoming leg above the outgoing one is a gain (711), below it a loss (942)."""
    difference = in_value - out_value
    if not difference:
        return None
    entry = {"amount": abs(difference), "content": "Різниця до курсу НБУ при купівлі / продажу валюти"}
    if difference > 0:
        entry |= {"dr": TRANSIT, "dr_subconto": _transit_subconto(cash_flow_item), "cr": GAIN, "cr_subconto": {}}
        side = "dr"
    else:
        entry |= {"dr": LOSS, "dr_subconto": {}, "cr": TRANSIT, "cr_subconto": _transit_subconto(cash_flow_item)}
        side = "cr"
    if out["currency"]:
        c.add_currency(entry, side, out["currency"], 0)
    return entry
