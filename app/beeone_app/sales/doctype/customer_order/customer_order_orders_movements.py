# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Customer Order: movements of the register «Customer Orders Register» (PRD-031) and the check of the shipped quantity.

Source of truth: docs/продажі/замовлення-покупця.md (sections «Рухи по регістрах», «Рухи замовлення-наряду по регістрах»,
«Скасування проведення і повторне проведення», «Статуси»). The order income is written for every stock and service row
in base units; an order of the state group «Завершене» also gets the expense of its unshipped balance; a «Скасоване»
order has no movements. Shipments (other registrars) are read from the register itself.
"""

from decimal import Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_registry import movements, save_check

STATE = "Customer Order State"
REGISTER = "Customer Orders Register"
ORDER_TYPES = ("stock", "service")


def state_group(doc):
    return frappe.db.get_value(STATE, doc.order_state, "state_group") if doc.get("order_state") else None


def _item_type(item):
    return frappe.db.get_value("Item", item, "item_type")


def _base_qty(row, field="qty") -> Decimal:
    return pricing._dec(row.get(field)) * pricing._dec(row.get("conversion_factor") or 1)


def order_lines(doc):
    """[(row number, row)] of the rows that the order puts into the register: stock and service rows, or works and own materials."""
    if doc.get("operation_kind") == "work_order":
        works = [(no, row) for no, row in enumerate(doc.get("works") or [], start=1)]
        materials = [
            (no, row)
            for no, row in enumerate(doc.get("materials") or [], start=1)
            if row.get("source_kind") == "own"
        ]
        return works + materials
    # «Товари» and «Послуги» (T-2755); the register is collapsed by the item, so the table of a row does not matter
    return [
        (no, row)
        for table in pricing.SALE_TABLES
        for no, row in enumerate(doc.get(table) or [], start=1)
        if row.get("item") and _item_type(row.item) in ORDER_TYPES
    ]


def reserve_lines(doc):
    """Rows with a reserve of a stock item: the stock rows of a sale order, the materials of a work order."""
    table = "materials" if doc.get("operation_kind") == "work_order" else pricing.TABLE
    return [
        row
        for row in doc.get(table) or []
        if row.get("item") and pricing._dec(row.get("reserve")) > 0 and _item_type(row.item) == "stock"
    ]


def ordered(doc) -> dict:
    """{(item, variant): base quantity} of the order rows, collapsed by the dimensions."""
    result: dict = {}
    for _no, row in order_lines(doc):
        key = (row.item, row.get("item_variant") or None)
        result[key] = result.get(key, Decimal(0)) + _base_qty(row)
    return result


def other_rows(doc, lock=False) -> list:
    """Rows of the order in the register written by other registrars (shipments), as (item, variant, qty)."""
    if not doc.get("name"):
        return []
    sql = (
        'SELECT "item", "item_variant", "qty" FROM "tabCustomer Orders Register" '
        'WHERE "customer_order" = %s AND NOT ("registrar_type" = %s AND "registrar" = %s)'
    )
    if lock:
        sql += " FOR UPDATE"
    return frappe.db.sql(sql, (doc.name, doc.doctype, doc.name))


def shipped(doc) -> dict:
    """{(item, variant): shipped base quantity}: what other registrars took away from the order."""
    result: dict = {}
    for item, variant, qty in other_rows(doc):
        key = (item, variant or None)
        result[key] = result.get(key, Decimal(0)) - Decimal(str(qty or 0))
    return {key: qty for key, qty in result.items() if qty}


def _number(value) -> str:
    number = Decimal(str(value)).normalize()
    return format(number.quantize(Decimal(1)) if number == number.to_integral_value() else number, "f")


@movements(REGISTER)
def orders_register(doc):
    group = state_group(doc)
    if group == "canceled":
        return []
    income = ordered(doc)
    rows = [
        {
            "organization": doc.organization,
            "customer_order": doc.name,
            "item": item,
            "item_variant": variant,
            "qty": float(qty),
            "shipment_date": doc.get("shipment_date"),
            "direction": "receipt",
        }
        for (item, variant), qty in income.items()
    ]
    if group == "completed":
        remaining = dict(income)
        for item, variant, qty in other_rows(doc, lock=True):
            key = (item, variant or None)
            remaining[key] = remaining.get(key, Decimal(0)) + Decimal(str(qty or 0))
        rows += [
            {
                "organization": doc.organization,
                "customer_order": doc.name,
                "item": item,
                "item_variant": variant,
                "qty": -float(qty),
                "shipment_date": doc.get("shipment_date"),
                "direction": "expense",
            }
            for (item, variant), qty in remaining.items()
            if qty > 0
        ]
    return rows


@save_check
def check_shipped_quantity(doc):
    """A posted order cannot get fewer units of an item than were already shipped."""
    # документ з 1С (перенесення й обмін): 1С — головна для своїх документів, перепроведення в ній цього не забороняє
    if frappe.flags.get("in_migration_utp"):
        return
    if doc.docstatus != 1 or doc.is_new():
        return
    done = shipped(doc)
    if not done:
        return
    total = ordered(doc)
    seen = set()
    for no, row in order_lines(doc):
        key = (row.item, row.get("item_variant") or None)
        if key in seen:
            continue
        seen.add(key)
        if key in done and total.get(key, Decimal(0)) < done[key]:
            frappe.throw(f"Кількість у рядку {no} менша за вже відвантажену ({_number(done[key])})")
    for key, qty in done.items():
        if key not in total:
            frappe.throw(f"Кількість у рядку 1 менша за вже відвантажену ({_number(qty)})")


def warn_if_shipped(doc):
    """On unposting: tell that the shipments of the order become incorrect."""
    if shipped(doc):
        frappe.msgprint(
            "За замовленням є відвантаження; після скасування проведення воно стане некоректним", indicator="orange"
        )
