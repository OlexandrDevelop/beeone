# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Privat24 (AutoClient API) export of payment orders (GRO-288).
Source: docs/гроші/обмін-з-банком.md, "Алгоритм вивантаження": the request carries the priority (`payment_priority`)
and the value date (`payment_date`, today when empty). The token is read from the rule by the caller and never logged.
"""

import frappe
from frappe.utils import getdate, today

URL = "https://acp.privatbank.ua/api/proxy/payment/create"
TIMEOUT = 30


def payload(order, date=None):
    """Request body of one payment order."""
    value_date = order.get("payment_date") or date or today()
    return {
        "document_number": order["number"],
        "recipient_nceo": order["recipient_code"],
        "recipient_ifi": order["recipient_mfo"],
        "recipient_account": order["recipient_iban"],
        "recipient_name": order["recipient_name"],
        "payer_account": order["payer_iban"],
        "amount": f"{float(order['amount']):.2f}",
        "payment_ccy": order.get("currency") or "UAH",
        "payment_destination": order["purpose"],
        "payment_type": "national",
        "payment_priority": str(order["priority"]),
        "payment_date": getdate(value_date).strftime("%Y-%m-%d"),
    }


def _post(body, token):
    """One HTTP call; a separate function so that it can be replaced in tests."""
    import requests

    response = requests.post(
        URL,
        json=body,
        headers={"Authorization": f"Token {token}", "Content-Type": "application/json;charset=utf-8"},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response.json() if response.content else {}


def send(order, token):
    """Send one payment order; raises on a transport or API error (the caller masks the secrets)."""
    result = _post(payload(order), token)
    if isinstance(result, dict) and (result.get("error") or result.get("errors")):
        frappe.throw(str(result.get("error") or result.get("errors")))
    return result
