# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Receipt: movements of the registers «Запаси» and «Запаси на складах» (expense) and the balance control (ROZ-083).

Source of truth: docs/роздріб/чек.md (Рухи по регістрах › Запаси, Запаси на складах; Перевірки при записі і проведенні).
Movements exist only for the statuses «Фіскалізовано» and «Очікує відправки». The quantity is in base units
(`qty × conversion_factor`); an expense is written with a negative quantity (and amount), as in the other documents.
Only rows of a stock item («Запас») move the stock; services do not. Rows with a zero quantity are not written;
a set («Набір») stays one row of the document and is expanded into its components here (ROZ-088): the quantity of a
component is `row qty × row conversion_factor × (component qty × component conversion_factor)`, the variant is the
one of the set composition, the control of the balances is by the components.

The cost («Запаси».amount): FIFO — the cost of the written-off batch layers (a row without a batch is split by the
layers of the oldest batches), the average method — 0 (the closing of the month sets it). The balance is read without
the rows of this very document, so it is the balance «before the document».
The control of negative balances stops the posting unless `allow_negative_stock` of the POS Register is on.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.retail import stock_adapter

DOCTYPE = "POS Receipt"
TABLE = "inventory"
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
MOVEMENT_REGISTERS = [STOCK, IN_WAREHOUSES]
FISCAL_STATUSES = ("fiscalized", "offline_pending")
MONEY = Decimal("0.01")
INSUFFICIENT = "Недостатньо „{0}“ на складі „{1}“: залишок {2}, потрібно {3}"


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


def _base_qty(row) -> Decimal:
    return _dec(row.get("qty")) * _dec(row.get("conversion_factor") or 1)


def bundle_components(row) -> list:
    """Composition of the set of the row (`Item Bundle Item` rows, in order); empty for a row that is not a set."""
    if not row.get("item") or frappe.db.get_value("Item", row.item, "item_type") != "bundle":
        return []
    return frappe.get_all(
        "Item Bundle Item",
        filters={"parent": row.item, "parenttype": "Item Bundle"},
        fields=["component", "item_variant", "qty", "uom", "conversion_factor", "cost_share"],
        order_by="idx asc",
    )


def expand_row(row) -> list:
    """[(component, item, variant, base qty)] for a set; [(None, item, variant, base qty)] for any other row."""
    components = bundle_components(row)
    if not components:
        return [(None, row.get("item"), row.get("item_variant") or None, _base_qty(row))]
    base = _base_qty(row)
    return [
        (c, c.component, c.item_variant or None, base * _dec(c.qty) * _dec(c.conversion_factor or 1))
        for c in components
    ]


def applies(doc) -> bool:
    return doc.get("receipt_status") in FISCAL_STATUSES


# ---------------------------------------------------------------- reading the balances


def _conditions(doc, item, variant, batch=None):
    conditions = ["`organization` = %(organization)s", "`warehouse` = %(warehouse)s", "`item` = %(item)s"]
    values = {"organization": doc.get("organization"), "warehouse": doc.get("warehouse"), "item": item}
    if variant:
        conditions.append("`item_variant` = %(variant)s")
        values["variant"] = variant
    else:
        conditions.append("(`item_variant` IS NULL OR `item_variant` = '')")
    if batch:
        conditions.append("`batch` = %(batch)s")
        values["batch"] = batch
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=DOCTYPE)
    return conditions, values


def _sums(doc, item, variant, batch=None):
    """(qty, amount) of the free stock («Запаси», no order) without the rows of this document."""
    conditions, values = _conditions(doc, item, variant, batch)
    conditions.append("(`customer_order` IS NULL OR `customer_order` = '')")
    rows = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabStock` where {' and '.join(conditions)}",  # noqa: S608
        values,
    )
    qty, amount = rows[0] if rows else (0, 0)
    return _dec(qty), _dec(amount)


def _layers(doc, item, variant):
    """[(batch, qty)] of the batches with a positive balance, the oldest first."""
    conditions, values = _conditions(doc, item, variant)
    conditions += ["`batch` IS NOT NULL", "`batch` != ''"]
    rows = frappe.db.sql(
        f"select `batch`, sum(`qty`) from `tabStock` where {' and '.join(conditions)} "  # noqa: S608
        "group by `batch` having sum(`qty`) > 0",
        values,
    )
    found = sorted((stock_adapter._age(batch), batch, _dec(qty)) for batch, qty in rows)
    return [(batch, qty) for _stamp, batch, qty in found]


def _unit_cost(doc, fifo, item, variant, batch) -> Decimal:
    """Cost of a base unit before the document: of the batch layer (FIFO); 0 for the average method."""
    if not fifo:
        return Decimal(0)
    qty, amount = _sums(doc, item, variant, batch)
    return amount / qty if qty > 0 else Decimal(0)


# ---------------------------------------------------------------- the rows of the document


def _stock_parts(doc):
    """[(row number, item, variant, batch, qty, fifo)] of the stock rows (components for a set).

    FIFO without a batch: split by the layers of the oldest batches.
    """
    result = []
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        if not row.get("item"):
            continue
        for component, item, variant, qty in expand_row(row):
            if qty <= 0 or frappe.db.get_value("Item", item, "item_type") != "stock":
                continue
            fifo = stock_adapter.uses_fifo(item, doc.get("organization"), doc.get("posting_date"))
            batch = None if component else (row.get("batch") or None)
            if batch or not fifo:
                result.append((no, item, variant, batch, qty, fifo))
                continue
            left = qty
            for layer_batch, layer_qty in _layers(doc, item, variant):
                if left <= 0:
                    break
                take = min(left, layer_qty)
                result.append((no, item, variant, layer_batch, take, fifo))
                left -= take
            if left > 0:
                result.append((no, item, variant, None, left, fifo))
    return result


def _order_warehouse(doc) -> bool:
    warehouse = doc.get("warehouse")
    return bool(warehouse) and bool(frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))


# ---------------------------------------------------------------- the registers


def stock_rows(doc) -> list[dict]:
    rows = []
    for no, item, variant, batch, qty, fifo in _stock_parts(doc):
        unit = _unit_cost(doc, fifo, item, variant, batch)
        rows.append(
            {
                "organization": doc.get("organization"),
                "warehouse": doc.get("warehouse"),
                "item": item,
                "item_variant": variant,
                "batch": batch,
                "customer_order": None,
                "production_order": None,
                "qty": -float(qty),
                "amount": -_money(qty * unit),
                "direction": "expense",
                "line_no": no,
            }
        )
    return rows


def in_warehouses_rows(doc) -> list[dict]:
    """Not for a warehouse with the order scheme; the bin is empty."""
    if _order_warehouse(doc):
        return []
    return [
        {
            "organization": doc.get("organization"),
            "warehouse": doc.get("warehouse"),
            "bin": None,
            "item": item,
            "item_variant": variant,
            "batch": batch,
            "qty": -float(qty),
            "direction": "expense",
            "line_no": no,
        }
        for no, item, variant, batch, qty, _fifo in _stock_parts(doc)
    ]


def collect(doc) -> dict[str, list[dict]]:
    """Movements of the stock registers; empty unless the receipt is fiscalized (or waits for sending)."""
    if not applies(doc):
        return {}
    return {STOCK: stock_rows(doc), IN_WAREHOUSES: in_warehouses_rows(doc)}


# ---------------------------------------------------------------- the control of the balances


def _allow_negative(doc) -> bool:
    register = doc.get("pos_register")
    return bool(register) and bool(frappe.db.get_value("POS Register", register, "allow_negative_stock"))


def check_balances(doc, movements=None) -> None:
    """The quantity of «Запаси» (organization / warehouse / item / variant / batch) must not become negative."""
    from beeone_app.inventory.balances import KEY_DIMENSIONS, _balance_before, _number

    if not applies(doc) or doc.docstatus == 2 or _allow_negative(doc):
        return
    rows = (movements if movements is not None else collect(doc)).get(STOCK) or []
    needs: dict = {}
    for row in rows:
        key = tuple((row.get(d) or None) for d in KEY_DIMENSIONS)
        needs[key] = needs.get(key, 0.0) - flt(row.get("qty"))
    for values, need in needs.items():
        key = dict(zip(KEY_DIMENSIONS, values, strict=True))
        before = _balance_before(key, need)
        if before - need >= 0:
            continue
        item = frappe.db.get_value("Item", key["item"], "item_name") or key["item"]
        warehouse = frappe.db.get_value("Business Unit", key["warehouse"], "title") or key["warehouse"]
        frappe.throw(_(INSUFFICIENT).format(item, warehouse, _number(before), _number(need)))
