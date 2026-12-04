# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Production Order: movements of «Production Orders Register» and the reserve in «Stock» (T-2262).

Source of truth: docs/виробництво/замовлення-на-виробництво.md («Рухи по регістрах», «Перевірки при записі і проведенні»).
- «Production Orders Register»: a receipt of `qty × conversion_factor` per row of `products` unless the state is
  «canceled»; the state «closed» adds an expense of the not yet produced balance of the order (А4).
- «Stock»: when `reserve_materials` is set and the order is «planned» or «in_progress», per row of `materials` with
  `reserve` > 0 an expense of the free balance and a receipt into the reserve (`production_order` = this order) on
  `warehouse_materials`; the amount is the average cost of the free balance (А15).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _

DOCTYPE = "Production Order"
ORDERS = "Production Orders Register"
STOCK = "Stock"
MOVEMENT_REGISTERS = [ORDERS, STOCK]
MONEY = Decimal("0.01")
RESERVE_STATES = ("planned", "in_progress")


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; the registers must exist)."""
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


def _base(row, field="qty") -> Decimal:
    return _dec(row.get(field)) * _dec(row.get("conversion_factor") or 1)


def _variant(row):
    return row.get("item_variant") or None


def _variant_condition(row, values) -> str:
    if _variant(row):
        values["variant"] = _variant(row)
        return "`item_variant` = %(variant)s"
    return "(`item_variant` IS NULL OR `item_variant` = '')"


def _own(doc, values) -> str:
    values.update(own=doc.get("name") or "", own_type=DOCTYPE)
    return "not (`registrar_type` = %(own_type)s and `registrar` = %(own)s)"


# ---------------------------------------------------------------- Production Orders Register


def _balance_of_others(doc, row) -> Decimal:
    """Balance of the order by the product, without the rows of this document (expenses are negative)."""
    values = {"order": doc.get("name") or "", "item": row.item}
    found = frappe.db.sql(
        "select coalesce(sum(`qty`), 0) from `tabProduction Orders Register` where `production_order` = %(order)s "
        f"and `item` = %(item)s and {_variant_condition(row, values)} and {_own(doc, values)}",
        values,
    )
    return _dec(found[0][0]) if found else Decimal(0)


def orders_rows(doc) -> list[dict]:
    if doc.get("state") == "canceled":
        return []
    rows = []
    for no, row in enumerate(doc.get("products") or [], start=1):
        qty = _base(row)
        if not row.get("item") or qty == 0:
            continue
        base = {
            "organization": doc.get("organization"),
            "production_order": doc.name,
            "item": row.item,
            "item_variant": _variant(row),
            "line_no": no,
        }
        rows.append({**base, "qty": float(qty), "direction": "receipt"})
        if doc.get("state") == "closed":
            left = qty + _balance_of_others(doc, row)
            if left > 0:
                rows.append({**base, "qty": -float(left), "direction": "expense"})
    return rows


# ---------------------------------------------------------------- Stock reserve


def _free_unit_cost(doc, row) -> Decimal:
    """Average cost of a base unit of the free balance (no order) before the document."""
    values = {"organization": doc.get("organization"), "warehouse": doc.get("warehouse_materials"), "item": row.item}
    found = frappe.db.sql(
        "select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabStock` "
        "where `organization` = %(organization)s and `warehouse` = %(warehouse)s and `item` = %(item)s "
        f"and {_variant_condition(row, values)} and (`production_order` is null or `production_order` = '') "
        f"and (`customer_order` is null or `customer_order` = '') and {_own(doc, values)}",
        values,
    )
    qty, amount = (_dec(found[0][0]), _dec(found[0][1])) if found else (Decimal(0), Decimal(0))
    return amount / qty if qty > 0 else Decimal(0)


def reserve_wanted(doc) -> bool:
    return bool(doc.get("reserve_materials")) and doc.get("state") in RESERVE_STATES


def stock_rows(doc) -> list[dict]:
    if not reserve_wanted(doc):
        return []
    rows = []
    for no, row in enumerate(doc.get("materials") or [], start=1):
        qty = _base(row, "reserve")
        if not row.get("item") or qty <= 0:
            continue
        amount = (qty * _free_unit_cost(doc, row)).quantize(MONEY, rounding=ROUND_HALF_UP)
        base = {
            "organization": doc.get("organization"),
            "warehouse": doc.get("warehouse_materials"),
            "item": row.item,
            "item_variant": _variant(row),
            "batch": None,
            "customer_order": None,
            "line_no": no,
        }
        rows.append({**base, "production_order": None, "qty": -float(qty), "amount": -float(amount), "direction": "expense"})
        rows.append({**base, "production_order": doc.name, "qty": float(qty), "amount": float(amount), "direction": "receipt"})
    return rows


def make_movements(doc) -> dict[str, list[dict]]:
    return {ORDERS: orders_rows(doc), STOCK: stock_rows(doc)}


# ---------------------------------------------------------------- checks


def check_post(doc):
    """Checks of the posting: rows of products, the quantity not below the produced one, the reserve within the quantity."""
    rows = [row for row in doc.get("products") or [] if row.get("item")]
    if not rows or not any(_dec(row.get("qty")) > 0 for row in rows):
        frappe.throw(_("Не заповнено список „Продукція“"))
    for no, row in enumerate(doc.get("products") or [], start=1):
        if _dec(row.get("qty")) < _dec(row.get("produced_qty")):
            frappe.throw(_("Кількість у рядку {0} менша за вже випущену").format(no))
    for no, row in enumerate(doc.get("materials") or [], start=1):
        if _dec(row.get("reserve")) > _dec(row.get("qty")):
            frappe.throw(_("Резерв у рядку {0} перевищує кількість").format(no))


def check_cancel(doc):
    """Unposting is refused while a posted Production or Material Allocation refers to the order."""
    for doctype in ("Production", "Material Allocation"):
        found = frappe.get_all(doctype, filters={"production_order": doc.name, "docstatus": 1}, pluck="name", limit=1)
        if found:
            frappe.throw(_("Скасуйте спочатку документи „{0}“").format(found[0]))
