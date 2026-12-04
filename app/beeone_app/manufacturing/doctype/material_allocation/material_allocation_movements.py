# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Material Allocation: movements of «Work In Progress» (T-2262).

Source of truth: docs/виробництво/розподіл-запасів.md («Підсумки документа», «Перевірки при записі і проведенні»,
«Рухи по регістрах»). For every row of `costs` and every row of `products` the share `distributed =
round(amount × share_percent / 100, 2)` is expensed from the unallocated balance (empty product) and received on the
product; the rest of the kopecks goes to the last product row. The accounting entry РЗ-1 is written by the accounting
subsystem.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _

DOCTYPE = "Material Allocation"
WIP = "Work In Progress"
MOVEMENT_REGISTERS = [WIP]
MONEY = Decimal("0.01")
HUNDRED = Decimal(100)


def ensure_movement_registers():
    """Declare the register the document writes (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = MOVEMENT_REGISTERS + [name for name in current if name not in MOVEMENT_REGISTERS]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value: Decimal) -> Decimal:
    return value.quantize(MONEY, rounding=ROUND_HALF_UP)


def distribution(doc) -> list[tuple[int, int, Decimal]]:
    """[(cost row number, product row number, distributed amount)] with the kopeck rest on the last product."""
    products = [(no, row) for no, row in enumerate(doc.get("products") or [], start=1) if row.get("item")]
    result = []
    for cost_no, cost in enumerate(doc.get("costs") or [], start=1):
        amount = _money(_dec(cost.get("amount")))
        if amount == 0 or not products:
            continue
        given = Decimal(0)
        for index, (no, row) in enumerate(products):
            if index == len(products) - 1:
                part = amount - given
            else:
                part = _money(amount * _dec(row.get("share_percent")) / HUNDRED)
            given += part
            result.append((cost_no, no, part))
    return result


def make_movements(doc) -> dict[str, list[dict]]:
    rows = []
    line = 0
    for cost_no, product_no, part in distribution(doc):
        if part == 0:
            continue
        cost = doc.costs[cost_no - 1]
        product = doc.products[product_no - 1]
        base = {
            "organization": doc.get("organization"),
            "department": doc.get("department"),
            "production_order": doc.get("production_order"),
            "cost_element": cost.cost_element,
        }
        line += 1
        rows.append({**base, "product": None, "product_variant": None, "amount": -float(part), "direction": "expense", "line_no": line})
        rows.append(
            {
                **base,
                "product": product.item,
                "product_variant": product.get("item_variant") or None,
                "amount": float(part),
                "direction": "receipt",
                "line_no": line,
            }
        )
    return {WIP: rows}


def check_post(doc):
    if not doc.get("costs"):
        frappe.throw(_("Не заповнено список „{0}“").format(_("Витрати")))
    if not doc.get("products"):
        frappe.throw(_("Не заповнено список „{0}“").format(_("Продукція")))
    for row in doc.costs:
        if _dec(row.get("amount")) <= 0:
            frappe.throw(_("Сума розподілу за елементом „{0}“ має бути більшою за нуль").format(row.cost_element))
        if _dec(row.get("amount")) > _dec(row.get("balance")):
            frappe.throw(
                _("Сума розподілу за елементом „{0}“ перевищує залишок НЗВ ({1})").format(
                    row.cost_element, row.get("balance") or 0
                )
            )
    if abs(sum((_dec(row.get("share_percent")) for row in doc.products), Decimal(0)) - HUNDRED) > Decimal("0.0001"):
        frappe.throw(_("Сума часток має дорівнювати 100 %"))
