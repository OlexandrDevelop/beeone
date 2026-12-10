# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Supplier Invoice for Payment: movements of the register «Payment Calendar» (ZAK-009).

Source of truth: docs/закупівлі/рахунок-постачальника.md («Рухи по регістрах»), docs/гроші/регістр-платіжний-календар.md
(«Хто пише»). A posted invoice writes one planned payment from the header: the plan receipt (`movement` = receipt)
with the payment direction, dated by `due_date`, the amount `document_amount` (the accounting currency by the rate of
the document). The planning document is the invoice, or the supplier order when the invoice refers to it, so that the
payments by the order reduce the same plan. No balance control; no other register is written.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

DOCTYPE = "Supplier Invoice for Payment"
REGISTER = "Payment Calendar"
MONEY = Decimal("0.01")


def ensure_movement_registers():
    """Declare the register the document writes (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements") or not frappe.db.exists("Register", REGISTER):
        return
    from frappe.beeone.registers import meta

    if meta.movement_registers(DOCTYPE) == [REGISTER]:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, [REGISTER])


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value: Decimal) -> float:
    return float(value.quantize(MONEY, rounding=ROUND_HALF_UP))


def payment_calendar_movements(doc):
    if doc.get("payment_schedule"):
        # T-2779: the rows of «Графік платежів» instead of one row on «Оплатити до»; the same planning document
        from beeone_app.settlements import payment_schedule

        order = doc.get("supplier_order")
        rows = payment_schedule.calendar_movements(doc, "Supplier Order" if order else DOCTYPE, order or doc.name)
        if rows and not rows[0].get("cash_flow_item"):
            frappe.throw("Не задано статтю виплат постачальникам")
        return rows
    amount = _dec(doc.get("document_amount"))
    if amount <= 0 or not doc.get("due_date"):
        return []
    from beeone_app.company.settings import get_setting

    cash_flow_item = get_setting("cash_flow_item_supplier_payments")
    if not cash_flow_item:
        frappe.throw("Не задано статтю виплат постачальникам")
    factor = (_dec(doc.get("exchange_rate")) or Decimal(1)) / (_dec(doc.get("exchange_multiplicity")) or Decimal(1))
    order = doc.get("supplier_order")
    return [
        {
            "payment_date": doc.due_date,
            "organization": doc.get("organization"),
            "direction": "payment",
            "cash_flow_item": cash_flow_item,
            "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"),
            "planning_document_type": "Supplier Order" if order else DOCTYPE,
            "planning_document": order or doc.name,
            "currency": doc.get("currency"),
            "amount_currency": _money(amount),
            "amount": _money(amount * factor),
            "movement": "receipt",
        }
    ]


def make_movements(doc) -> dict[str, list[dict]]:
    """{register: rows} of the posted Supplier Invoice for Payment."""
    return {REGISTER: payment_calendar_movements(doc)}
