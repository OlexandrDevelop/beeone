# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""POS Receipt: movements of the register «Книга обліку доходів і витрат» (Tax Book Entry) (ROZ-086).

Source of truth: docs/роздріб/чек.md (Рухи по регістрах › Книга обліку доходів і витрат).
Movements exist only for the statuses «Фіскалізовано» and «Очікує відправки».

Only a sole proprietor on the general system (`tax_adapter.book_kind` = "fop_general") gets a record: one expense
`cost_of_goods` on the date of the receipt, its amount is the cost of the expense in «Запаси» for this receipt
(initially by the estimate, the closing of the month refines it). A zero cost gives no record. The income is written by
the retail sales report, not by the receipt, so that nothing is counted twice.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.retail import posting_stock, tax_adapter

DOCTYPE = "POS Receipt"
BOOK = "Tax Book Entry"
MOVEMENT_REGISTERS = [BOOK, "Income Expense", "Management Entry"]
COST_ITEM = "cost_of_goods"
FOP_GENERAL = "fop_general"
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


def _cost(doc) -> Decimal:
    """The cost of the expense of «Запаси» for the receipt (positive)."""
    total = sum((Decimal(str(-(row.get("amount") or 0))) for row in posting_stock.stock_rows(doc)), Decimal(0))
    return total.quantize(MONEY, rounding=ROUND_HALF_UP)


def book_rows(doc) -> list[dict]:
    if tax_adapter.book_kind(doc.get("organization"), doc.get("posting_date")) != FOP_GENERAL:
        return []
    amount = _cost(doc)
    if amount <= 0:
        return []
    return [
        {
            "organization": doc.get("organization"),
            "entry_kind": "expense",
            "counterparty": doc.get("counterparty"),
            "item": frappe.db.get_value("Income Expense Item", {"predefined_id": COST_ITEM}),
            "amount": float(amount),
            "vat_amount": 0,
            "entry_date": doc.get("posting_date"),
            "direction": "receipt",
            "line_no": 1,
        }
    ]


def collect(doc) -> dict[str, list[dict]]:
    """Movements of the book; empty unless the receipt is fiscalized (or waits for sending)."""
    if not posting_stock.applies(doc):
        return {}
    return {BOOK: book_rows(doc)}
