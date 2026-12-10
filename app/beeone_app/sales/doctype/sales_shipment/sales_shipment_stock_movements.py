# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Sales Shipment: movements of the registers «Запаси», «Запаси на складах», «Запаси до відвантаження»,
«Серійні номери в запасах» (PRD-067).

Source of truth: docs/продажі/видаткова-накладна.md (А7; «Рухи по регістрах»; «Скасування проведення і повторне
проведення»). The quantity is in base units (`qty × conversion_factor`); rows with a zero quantity are not written.
An expense is written with a negative quantity (and amount), a receipt with a positive one, as in the other documents.
Cancelling removes all the rows and editing a posted document rewrites them in one step: both are done by the
platform from the list returned here. The control of negative balances is in `sales_shipment_balance_checks.py`.

A7: the row is first split by the batch layers (only for the FIFO method and a row without a batch: from the oldest
layer), then every part takes the reserve under `row_order` (the register «Запаси», dimension «замовлення»), the rest
is the free balance. The cost of a part is the cost of the batch layer (FIFO) or the preliminary average of the item
(average by month; the closing of the month sets the final one). The balance is read without the rows of this very
document, so it is the balance «before the document» both at posting and at editing in place.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_shipment import sales_shipment_bundles as bundles
from beeone_app.sales.doctype.sales_shipment.sales_shipment_items_form import CONSIGNED, TABLE, _uses_fifo
from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import movements
from beeone_app.sales.doctype.sales_shipment.sales_shipment_serials_form import SERIALS

DOCTYPE = "Sales Shipment"
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
TO_SHIP = "Stock To Ship"
SERIAL_STOCK = "Serial Numbers Stock"
MOVEMENT_REGISTERS = [STOCK, IN_WAREHOUSES, TO_SHIP, SERIAL_STOCK]
MONEY = Decimal("0.01")
RECEIPT = "Purchase Receipt"


def ensure_movement_registers():
    """Declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


# ---------------------------------------------------------------- reading the balances


def _own_filter(doc, conditions, values):
    """Without the rows of this document and only the movements up to its moment (T-2562): a repost of a past
    document reads the stock as it was then, not with the later shipments (the cost of the rest of a batch on a few
    units gave 15.9M instead of 27k)."""
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=DOCTYPE)
    if doc.get("posting_date"):
        conditions.append(
            "(`posting_date` < %(moment_date)s OR (`posting_date` = %(moment_date)s AND `posting_time` <= %(moment_time)s))"
        )
        values.update(moment_date=doc.posting_date, moment_time=doc.get("posting_time") or "23:59:59")


def _stock_sums(doc, item, variant, batch=None, order=None, any_order=True):
    """(qty, amount) of the register «Запаси» without the rows of this document.

    `order` filters the reserve of an order; with `any_order` False and no `order` only the free balance is read.
    """
    conditions = [
        "`organization` = %(organization)s",
        "`warehouse` = %(warehouse)s",
        "`item` = %(item)s",
    ]
    values = {
        "organization": doc.get("organization"),
        "warehouse": doc.get("warehouse"),
        "item": item,
    }
    if variant:
        conditions.append("`item_variant` = %(variant)s")
        values["variant"] = variant
    else:
        conditions.append("(`item_variant` IS NULL OR `item_variant` = '')")
    if batch:
        conditions.append("`batch` = %(batch)s")
        values["batch"] = batch
    if order:
        conditions.append("`customer_order` = %(order)s")
        values["order"] = order
    elif not any_order:
        conditions.append("(`customer_order` IS NULL OR `customer_order` = '')")
    _own_filter(doc, conditions, values)
    rows = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabStock` where {' and '.join(conditions)}",
        values,
    )
    qty, amount = rows[0] if rows else (0, 0)
    return Decimal(str(qty or 0)), Decimal(str(amount or 0))


def _layers(doc, item, variant):
    """[(batch, qty)] of the batches of the item with a positive balance, the oldest first."""
    conditions = [
        "`organization` = %(organization)s",
        "`warehouse` = %(warehouse)s",
        "`item` = %(item)s",
        "`batch` IS NOT NULL",
        "`batch` != ''",
    ]
    values = {"organization": doc.get("organization"), "warehouse": doc.get("warehouse"), "item": item}
    if variant:
        conditions.append("`item_variant` = %(variant)s")
        values["variant"] = variant
    else:
        conditions.append("(`item_variant` IS NULL OR `item_variant` = '')")
    _own_filter(doc, conditions, values)
    rows = frappe.db.sql(
        f"select `batch`, sum(`qty`) from `tabStock` where {' and '.join(conditions)} "
        "group by `batch` having sum(`qty`) > 0",
        values,
    )
    found = []
    for batch, qty in rows:
        meta = frappe.db.get_value("Item Batch", batch, ["manufacturing_date", "creation"], as_dict=True)
        stamp = str((meta.manufacturing_date or meta.creation) if meta else "")
        found.append((stamp, batch, Decimal(str(qty))))
    found.sort(key=lambda entry: (entry[0], entry[1]))
    return [(batch, qty) for _stamp, batch, qty in found]


def _fifo_queue(doc, item, variant):
    """[[qty, amount]] of the receipt layers of the item without a batch that are not yet written off, the oldest first.

    The register «Запаси» is read in the order of the movements (without this document): a receipt makes a layer, an
    expense takes the quantity from the oldest layers.
    """
    conditions = [
        "`organization` = %(organization)s",
        "`warehouse` = %(warehouse)s",
        "`item` = %(item)s",
        "(`batch` IS NULL OR `batch` = '')",
    ]
    values = {"organization": doc.get("organization"), "warehouse": doc.get("warehouse"), "item": item}
    if variant:
        conditions.append("`item_variant` = %(variant)s")
        values["variant"] = variant
    else:
        conditions.append("(`item_variant` IS NULL OR `item_variant` = '')")
    _own_filter(doc, conditions, values)
    rows = frappe.db.sql(
        f"select `qty`, `amount`, `registrar_type`, `registrar` from `tabStock` where {' and '.join(conditions)} "
        "order by `posting_date`, `posting_time`, `creation`, `name`",
        values,
    )
    extra = _landed_per_unit(doc, item, variant, rows)
    queue = []
    for qty, amount, registrar_type, registrar in rows:
        qty, amount = Decimal(str(qty or 0)), Decimal(str(amount or 0))
        if qty > 0:
            # a receipt layer carries the additional costs allocated to its receipt (1С: the batch cost with delivery)
            if registrar_type == RECEIPT and registrar in extra:
                amount += extra[registrar] * qty
            queue.append([qty, amount])
            continue
        left = -qty
        while left > 0 and queue:
            take = min(left, queue[0][0])
            queue[0][1] -= queue[0][1] * take / queue[0][0]
            queue[0][0] -= take
            left -= take
            if queue[0][0] <= 0:
                queue.pop(0)
    return queue


def _landed_per_unit(doc, item, variant, rows):
    """{purchase receipt: additional cost per base unit} of the item: «Додаткові витрати» (Landed Cost, posted, whatever
    their date: the cost of a batch is its purchase with its delivery) allocated to the receipts of the layers, spread
    over the received quantity of the item. Their own
    rows of «Запаси» have no quantity, so the FIFO queue would lose them (user 2026-11-23: the batch cost of 1С includes
    the delivery)."""
    received: dict = {}
    for qty, _amount, registrar_type, registrar in rows:
        if registrar_type == RECEIPT and qty and Decimal(str(qty)) > 0:
            received[registrar] = received.get(registrar, Decimal(0)) + Decimal(str(qty))
    if not received:
        return {}
    conditions = ["lc.docstatus = 1", "lcr.item = %(item)s", "lcr.receipt in %(receipts)s", "lc.organization = %(organization)s"]
    values = {"item": item, "receipts": tuple(received), "organization": doc.get("organization")}
    if variant:
        conditions.append("lcr.item_variant = %(variant)s")
        values["variant"] = variant
    allocated = dict(frappe.db.sql(
        f"""select lcr.receipt, sum(lcr.allocated_amount) from `tabLanded Cost Receipt` lcr
        join `tabLanded Cost` lc on lc.name = lcr.parent where {' and '.join(conditions)} group by lcr.receipt""",
        values,
    ))
    # «Коригування вартості партій» changes the cost of the batch of its receipt the same way
    from beeone_app.inventory.doctype.stock_cost_adjustment.stock_cost_adjustment import adjustments

    for (receipt, adj_item, adj_variant, _batch), delta in adjustments(doc.get("organization"), receipts=list(received)).items():
        if adj_item == item and adj_variant == (variant or ""):
            allocated[receipt] = Decimal(str(allocated.get(receipt) or 0)) + delta
    return {receipt: Decimal(str(amount or 0)) / received[receipt] for receipt, amount in allocated.items() if received.get(receipt)}


def _unit_cost(doc, fifo, item, variant, batch, qty=None):
    """Cost of a base unit before the document: of the batch layer or of the oldest receipts (FIFO) or the average of the item."""
    if fifo and not batch and qty:
        need, total = Decimal(qty), Decimal(0)
        for layer_qty, layer_amount in _fifo_queue(doc, item, variant):
            take = min(need, layer_qty)
            total += layer_amount * take / layer_qty
            need -= take
            if need <= 0:
                return total / Decimal(qty)
        if total > 0:  # the layers do not cover the quantity: the rest goes at the average of what is read
            return total / (Decimal(qty) - need)
    on_hand, amount = _stock_sums(doc, item, variant, batch if fifo else None)
    return amount / on_hand if on_hand > 0 else Decimal(0)


# ---------------------------------------------------------------- the rows of the document


def _base_qty(row) -> Decimal:
    return pricing._dec(row.get("qty")) * pricing._dec(row.get("conversion_factor") or 1)


def _stock_rows(doc):
    """[(row number, row)] of the rows with a stock item and a non-zero quantity."""
    result = []
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        if not row.get("item"):
            continue
        # a set is posted by its components (NOM-06)
        for part in bundles.components(row):
            if _base_qty(part) == 0:
                continue
            if frappe.db.get_value("Item", part.item, "item_type") == "stock":
                result.append((no, part))
    return result


def _is_own(row) -> bool:
    return row.get("stock_owner") != CONSIGNED


def _order_warehouse(doc) -> bool:
    warehouse = doc.get("warehouse")
    return bool(warehouse) and bool(frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))


def _batch_parts(doc, row, qty: Decimal, fifo: bool):
    """[(batch, qty)]: the row as is, or split by the layers of the oldest batches (a row without a batch, FIFO)."""
    batch = row.get("batch") or None
    if batch or not fifo or not _is_own(row):
        return [(batch, qty)]
    parts, left = [], qty
    for layer_batch, layer_qty in _layers(doc, row.item, row.get("item_variant") or None):
        if left <= 0:
            break
        take = min(left, layer_qty)
        parts.append((layer_batch, take))
        left -= take
    if left > 0:
        parts.append((None, left))
    return parts


def _parts(doc):
    """[(row number, row, batch, qty, fifo)] of every stock row split by the batch layers (А7), the zero parts dropped."""
    result = []
    for no, row in _stock_rows(doc):
        fifo = _uses_fifo(doc, row.item)
        for batch, qty in _batch_parts(doc, row, _base_qty(row), fifo):
            if qty > 0:
                result.append((no, row, batch, qty, fifo))
    return result


def _money(value: Decimal) -> float:
    return float(value.quantize(MONEY, rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------- the registers


@movements(STOCK)
def stock_movements(doc):
    """Expense of the own rows: the reserve under `row_order` first, then the free balance (А7)."""
    rows = []
    used: dict = {}
    for no, row, batch, qty, fifo in _parts(doc):
        if not _is_own(row):
            continue
        variant = row.get("item_variant") or None
        unit = _unit_cost(doc, fifo, row.item, variant, batch, qty)
        order = row.get("row_order") or None
        reserve = Decimal(0)
        if order:
            key = (order, row.item, variant, batch)
            have, _amount = _stock_sums(doc, row.item, variant, batch, order=order)
            reserve = min(qty, max(have - used.get(key, Decimal(0)), Decimal(0)))
            used[key] = used.get(key, Decimal(0)) + reserve
        for part_order, part_qty in ((order, reserve), (None, qty - reserve)):
            if part_qty <= 0:
                continue
            rows.append(
                {
                    "organization": doc.get("organization"),
                    "warehouse": doc.get("warehouse"),
                    "item": row.item,
                    "item_variant": variant,
                    "batch": batch,
                    "customer_order": part_order,
                    "qty": -float(part_qty),
                    "amount": -_money(part_qty * unit),
                    "direction": "expense",
                    "line_no": no,
                }
            )
    return rows


@movements(STOCK)
def processor_stock_movements(doc):
    """«Передача в переробку»: the raw material arrives at `processor_warehouse` at the cost of the expense, so that the
    Processor Report reads its unit cost there (А6) and the balance of 206 matches the register."""
    if doc.get("operation_kind") != "processing_transfer" or not doc.get("processor_warehouse"):
        return []
    return [
        {**row, "warehouse": doc.get("processor_warehouse"), "customer_order": None, "qty": -row["qty"],
            "amount": -row["amount"], "direction": "receipt"}
        for row in stock_movements(doc)
    ]


def line_costs(doc) -> dict:
    """{(line no, item, variant): cost} of the own stock rows — the expense amount of «Запаси» (FIFO with the delivery
    of the batch, or the average). The document writes it as the cost of sales at posting, as 1С did (user 2026-11-23);
    the closing of the month only corrects it. Counted once a posting (`doc.flags`)."""
    cached = doc.flags.get("hf_line_costs")
    if cached is not None:
        return cached
    costs: dict = {}
    for row in stock_movements(doc):
        key = (row["line_no"], row["item"], row.get("item_variant") or None)
        costs[key] = costs.get(key, Decimal(0)) - Decimal(str(row["amount"]))
    doc.flags.hf_line_costs = costs
    return costs


@movements(IN_WAREHOUSES)
def in_warehouses_movements(doc):
    """Expense of the physical stock (own and consigned rows) of a warehouse that does not use the order scheme."""
    if _order_warehouse(doc):
        return []
    return [
        {
            "organization": doc.get("organization"),
            "warehouse": doc.get("warehouse"),
            "bin": row.get("bin") or None,
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": batch,
            "qty": -float(qty),
            "direction": "expense",
            "line_no": no,
        }
        for no, row, batch, qty, _fifo in _parts(doc)
    ]


@movements(TO_SHIP)
def to_ship_movements(doc):
    """Receipt «оформлено, але не відвантажено» of an order warehouse; the outgoing order closes it."""
    if not _order_warehouse(doc):
        return []
    return [
        {
            "organization": doc.get("organization"),
            "warehouse": doc.get("warehouse"),
            "basis_document_type": DOCTYPE,
            "basis_document": doc.name,
            "item": row.item,
            "item_variant": row.get("item_variant") or None,
            "batch": batch,
            "qty": float(qty),
            "direction": "receipt",
            "line_no": no,
        }
        for no, row, batch, qty, _fifo in _parts(doc)
    ]


@movements(SERIAL_STOCK)
def serial_movements(doc):
    """Each serial number: expense «На складі» and receipt «Відвантажено» (for a commission also «Відвантажено»)."""
    rows = []
    inventory = doc.get(TABLE) or []
    for number in doc.get(SERIALS) or []:
        if not number.get("serial_number"):
            continue
        index = int(number.get("inventory_row") or 0)
        bin_ = (inventory[index - 1].get("bin") if 0 < index <= len(inventory) else None) or None
        base = {
            "organization": doc.get("organization"),
            "serial_number": number.serial_number,
            "warehouse": doc.get("warehouse"),
            "bin": bin_,
            "line_no": index,
        }
        rows.append({**base, "state": "in_stock", "qty": -1, "direction": "expense"})
        rows.append({**base, "state": "shipped", "qty": 1, "direction": "receipt"})
    return rows
