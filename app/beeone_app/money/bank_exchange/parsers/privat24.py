# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Privat24 AutoClient API statement parser (GRO-285). Source of truth: docs/гроші/обмін-з-банком.md.

Request: GET {API}/statements/transactions?acc=<IBAN>&startDate=dd-MM-yyyy&endDate=dd-MM-yyyy&limit=100
with the header `token` (`options.access_token` of the rule, fallback `api_key`); the pages are read
through `followId` while `exist_next_page` is true. The period (<= 90 days) is checked by the run (GRO-282).
`external_id` = `REF` + `REFN`; `TRANTYPE` C is a receipt (+), D is a write-off (-).
"""

from datetime import datetime

import frappe
import requests
from frappe.utils import flt, getdate

API = "https://acp.privatbank.ua/api"
PAGE_LIMIT = 100
MAX_PAGES = 1000
TIMEOUT = 20  # seconds, also used by monobank.py


def get_json(url, headers=None, params=None):
    """GET `url` and return the JSON body. Any failure raises a message that does not contain the token."""
    try:
        response = requests.get(url, headers=headers, params=params, timeout=TIMEOUT)
    except requests.Timeout:
        frappe.throw("Час очікування відповіді банку вичерпано")
    except requests.RequestException:
        frappe.throw("Помилка зв'язку з банком")
    if response.status_code >= 400:
        frappe.throw(f"Помилка API банку: HTTP {response.status_code}")
    try:
        return response.json()
    except ValueError:
        frappe.throw("Банк повернув відповідь у неочікуваному форматі")


def token_of(run, *keys):
    """Decrypted token of the rule of the run (first non-empty of `keys`)."""
    from beeone_app.money.bank_exchange.settings import get_secret

    for key in keys:
        value = get_secret(run.exchange_rule, key)
        if value:
            return value
    frappe.throw("Не налаштовано ключ доступу до API банку")



def _date(value):
    return getdate(value).strftime("%d-%m-%Y")


def _bank_date(value):
    """Date of a transaction: `dd.MM.yyyy` (AutoClient) or an ISO date."""
    try:
        return datetime.strptime(str(value), "%d.%m.%Y").date()
    except ValueError:
        return getdate(value)


def parse(run):
    iban = frappe.db.get_value("Bank Account", run.bank_account, "iban")
    headers = {"token": token_of(run, "access_token", "api_key"), "Content-Type": "application/json;charset=cp1251"}
    params = {"acc": iban, "startDate": _date(run.period_from), "endDate": _date(run.period_to), "limit": PAGE_LIMIT}
    rows = []
    for _page in range(MAX_PAGES):
        data = get_json(f"{API}/statements/transactions", headers=headers, params=dict(params))
        if not isinstance(data, dict) or data.get("status", "SUCCESS") != "SUCCESS":
            frappe.throw("Банк відхилив запит виписки")
        rows.extend(_row(item) for item in data.get("transactions") or [])
        if not data.get("exist_next_page"):
            break
        params["followId"] = data.get("next_page_id")
    return rows


def _row(item):
    amount = abs(flt(item.get("BPL_SUM"), 2))
    if str(item.get("TRANTYPE") or "").upper() == "D":
        amount = -amount
    return {
        "operation_date": _bank_date(item.get("DAT_OD") or item.get("DAT_KL")),
        "amount": amount,
        "counterparty_iban": item.get("AUT_CNTR_ACC"),
        "counterparty_code": item.get("AUT_CNTR_CRF"),
        "counterparty_name": item.get("AUT_CNTR_NAM"),
        "bank_document_number": item.get("NUM_DOC"),
        "payment_purpose": item.get("OSND"),
        "external_id": f"{item.get('REF') or ''}{item.get('REFN') or ''}",
    }


# Status of a sent payment order (refresh_status). The order name is the reference given to the bank by the export (GRO-288).
PAYMENT_STATUS_PATH = "/payments/status"
REJECTED_WORDS = ("reject", "declin", "error", "fail", "відхил", "помил")


def payment_status(run, order):
    """`rejected` when the bank rejected the payment order, otherwise `accepted` (waits for the statement)."""
    headers = {"token": token_of(run, "access_token", "api_key"), "Content-Type": "application/json;charset=cp1251"}
    data = get_json(f"{API}{PAYMENT_STATUS_PATH}", headers=headers, params={"ref": order})
    status = str((data or {}).get("status") or "").lower() if isinstance(data, dict) else ""
    return "rejected" if any(word in status for word in REJECTED_WORDS) else "accepted"
