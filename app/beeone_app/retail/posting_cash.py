# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Receipt: movements of the registers «Гроші в касах РРО» and «Розрахунки з еквайрерами» (receipt) (ROZ-085).

Source of truth: docs/роздріб/чек.md (Рухи по регістрах › Гроші в касах РРО, Розрахунки з еквайрерами).
Movements exist only for the statuses «Фіскалізовано» and «Очікує відправки».

The cash amount is the sum of the payment rows `cash`. The table of payments is already without the change
(Σ payments = `document_amount`, the change is given back from the cash received), so the change is not subtracted
a second time. The acquirer's debt is the sum of the payment rows `card`; the commission is not written.
Bonus payments move neither register. A register without a payment of its kind gets no record.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.retail import posting_stock

DOCTYPE = "POS Receipt"
PAYMENTS = "payments"
CASH_REGISTER = "POS Cash Register"
ACQUIRING = "Acquiring Settlements"
MOVEMENT_REGISTERS = [CASH_REGISTER, ACQUIRING]
MONEY = Decimal("0.01")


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


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value: Decimal) -> float:
    return float(value.quantize(MONEY, rounding=ROUND_HALF_UP))


def _paid(doc, kind: str) -> Decimal:
    return sum((_dec(row.get("amount")) for row in doc.get(PAYMENTS) or [] if row.get("payment_kind") == kind), Decimal(0))


def cash_rows(doc) -> list[dict]:
    amount = _paid(doc, "cash")
    if not amount:
        return []
    return [
        {
            "organization": doc.get("organization"),
            "pos_register": doc.get("pos_register"),
            "currency": doc.get("currency"),
            "shift": doc.get("shift"),
            "amount": _money(amount),
            "movement_kind": "sale",
            "direction": "receipt",
            "line_no": 1,
        }
    ]


def acquiring_rows(doc) -> list[dict]:
    amount = _paid(doc, "card")
    if not amount:
        return []
    return [
        {
            "organization": doc.get("organization"),
            "acquiring_terminal": doc.get("acquiring_contract"),
            "currency": doc.get("currency"),
            "settlement_document_type": DOCTYPE,
            "settlement_document": doc.name,
            "amount_currency": _money(amount),
            "amount": _money(amount),
            "direction": "receipt",
            "line_no": 1,
        }
    ]


def collect(doc) -> dict[str, list[dict]]:
    """Movements of the cash and acquiring registers; empty unless the receipt is fiscalized (or waits for sending)."""
    if not posting_stock.applies(doc):
        return {}
    return {CASH_REGISTER: cash_rows(doc), ACQUIRING: acquiring_rows(doc)}
