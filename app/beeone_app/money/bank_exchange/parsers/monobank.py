# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Monobank API statement parser (GRO-285). Source of truth: docs/гроші/обмін-з-банком.md, "Період з/по", "Налаштування обміну рахунку".

Request: GET {API}/personal/statement/{account}/{from}/{to} with the header `X-Token`; the period is
unix time, at most 31 days (checked by the run, GRO-282). `account` is `options.account_id` of the rule
(`0` - the default account of the token). Amounts are in kopecks. The rate limit (1 request per 60 s
per account) is applied by `rate_limit`.
"""

import calendar
from datetime import datetime, timezone

import frappe
from frappe.utils import add_days, flt, getdate

from beeone_app.money.bank_exchange import rate_limit
from beeone_app.money.bank_exchange.parsers.privat24 import get_json, token_of
from beeone_app.money.bank_exchange.settings import _options

API = "https://api.monobank.ua/personal/statement"


def _unix(day, end=False):
    """Unix time of the start (or the last second) of a date, UTC."""
    moment = calendar.timegm(getdate(day).timetuple())
    return moment + 86399 if end else moment


def build_url(run):
    account = _options(run.exchange_rule).get("account_id") or "0"
    return f"{API}/{account}/{_unix(run.period_from)}/{_unix(run.period_to, end=True)}"


def parse(run):
    """Request the statement of the period and return the rows of the pipeline."""
    rate_limit.check_monobank(run.bank_account)
    token = token_of(run, "access_token")
    rate_limit.touch_monobank(run.bank_account)
    data = get_json(build_url(run), headers={"X-Token": token})
    if not isinstance(data, list):
        frappe.throw("Банк повернув відповідь у неочікуваному форматі")
    return [_row(item) for item in data]


def _row(item):
    stamp = datetime.fromtimestamp(int(item["time"]), tz=timezone.utc).date()
    return {
        "operation_date": stamp,
        "amount": flt(item.get("amount"), 2) / 100,
        "counterparty_iban": item.get("counterIban"),
        "counterparty_code": item.get("counterEdrpou"),
        "counterparty_name": item.get("counterName") or item.get("description"),
        "bank_document_number": None,
        "payment_purpose": item.get("comment") or item.get("description"),
        "external_id": item.get("id"),
    }
