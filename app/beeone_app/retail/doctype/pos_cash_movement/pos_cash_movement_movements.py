# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Cash Movement: movements of the registers «Гроші в касах РРО» and «Гроші» (ROZ-130).

Source of truth: docs/роздріб/службове-внесення-видача.md («Рухи по регістрах»). Movements exist only for the
statuses «Фіскалізовано» and «Очікує відправки».

* «Гроші в касах РРО»: «Внесення» (`service_in`) is a receipt, «Видача» (`service_out`) an expense (negative amount);
  the balance of the POS register must not go negative.
* «Гроші»: the counterpart side, only when the counterparty is a cash box (`counterparty_kind` = `cash_box`):
  «Внесення» is an expense from the cash box of the organization, «Видача» a receipt into it. A bank account gets no
  record from this document (the receipt on the account is created automatically by the collection, T-925).
"""

import frappe

from beeone_app.retail import posting_stock

DOCTYPE = "POS Cash Movement"
POS_CASH = "POS Cash Register"
CASH = "Cash Balance"
MOVEMENT_REGISTERS = [POS_CASH, CASH]
SERVICE_IN = "service_in"


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; keeps registers declared by other parts)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def _amount(doc) -> float:
    return round(float(doc.get("amount") or 0), 2)


def _sign(doc) -> int:
    return 1 if doc.get("operation_kind") == SERVICE_IN else -1


def pos_cash_rows(doc) -> list[dict]:
    amount = _amount(doc)
    if amount <= 0:
        return []
    sign = _sign(doc)
    return [
        {
            "organization": doc.get("organization"),
            "pos_register": doc.get("pos_register"),
            "currency": doc.get("currency"),
            "shift": doc.get("shift"),
            "amount": sign * amount,
            "movement_kind": doc.get("operation_kind") or SERVICE_IN,
            "direction": "receipt" if sign > 0 else "expense",
            "line_no": 1,
        }
    ]


def cash_rows(doc) -> list[dict]:
    amount = _amount(doc)
    if amount <= 0 or not doc.get("cash_box") or doc.get("counterparty_kind") != "cash_box":
        return []
    sign = -_sign(doc)
    return [
        {
            "organization": doc.get("organization"),
            "cash_kind": "cash",
            "cash_account_type": "Cash Box",
            "cash_account": doc.cash_box,
            "currency": doc.get("currency"),
            "amount_currency": sign * amount,
            "amount": sign * amount,
            "direction": "receipt" if sign > 0 else "expense",
            "line_no": 1,
        }
    ]


def collect(doc) -> dict[str, list[dict]]:
    """Rows of both registers; empty unless the document is fiscalized (or waits for sending)."""
    if not posting_stock.applies(doc):
        return {}
    return {POS_CASH: pos_cash_rows(doc), CASH: cash_rows(doc)}


def check_balances(doc, movements: dict) -> None:
    """The balance of the POS register and of the cash box of the organization must not become negative."""
    from beeone_app.money import balances as money_balances
    from beeone_app.retail import balances as retail_balances

    retail_balances.check_pos_cash(doc, movements.get(POS_CASH))
    money_balances.check_cash_balance(doc, movements.get(CASH))
