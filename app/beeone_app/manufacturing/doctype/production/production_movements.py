# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Production: movements of the registers «Запаси», «Запаси на складах», «Запаси до відвантаження / до отримання»,
«Незавершене виробництво» and «Замовлення на виробництво» (VYR-008).

Source of truth: docs/виробництво/виробництво.md («Рухи по регістрах», «Скасування проведення і повторне проведення»).
Quantities are in base units (`qty × conversion_factor`); an expense is written with a negative quantity (amount),
a receipt with a positive one; rows with a zero quantity are not written. Cancelling removes all the rows and editing
a posted document rewrites them in one step: both are done by the platform from the dict returned by `make_movements`.
The accounting register (ВР-1…ВР-4) is written by the accounting subsystem, the FIFO cost layers by the month closing.

Assembly: the materials are expensed from `source_warehouse` (the reserve of `production_order` first, then the free
balance; the cost is the average of the balance before the document, А15), the products are received on
`target_warehouse` with `products.amount`. Disassembly: the disassembled item (table «Продукція») is expensed, the
components (table «Матеріали») are received with `materials.amount`. Only the rows of stock items are written.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

DOCTYPE = "Production"
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
TO_SHIP = "Stock To Ship"
TO_RECEIVE = "Stock To Receive"
WIP = "Work In Progress"
ORDERS = "Production Orders Register"
MOVEMENT_REGISTERS = [STOCK, IN_WAREHOUSES, TO_SHIP, TO_RECEIVE, WIP, ORDERS, "Income Expense", "Management Entry"]
MONEY = Decimal("0.01")
HUNDRED = Decimal(100)
RELEASED_ELEMENTS = ("labour", "ssc", "other")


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


# ---------------------------------------------------------------- helpers


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value: Decimal) -> float:
    return float(value.quantize(MONEY, rounding=ROUND_HALF_UP))


def _base_qty(row) -> Decimal:
    return _dec(row.get("qty")) * _dec(row.get("conversion_factor") or 1)


def _is_stock(row) -> bool:
    return bool(row.get("item")) and frappe.db.get_value("Item", row.item, "item_type") == "stock"


def _rows(doc, table):
    """[(row number, row)] of the stock rows with a non-zero quantity."""
    return [
        (no, row)
        for no, row in enumerate(doc.get(table) or [], start=1)
        if _is_stock(row) and _base_qty(row) != 0
    ]


def _assembly(doc) -> bool:
    return (doc.get("operation_kind") or "assembly") == "assembly"


def _expense_rows(doc):
    """(table, warehouse) of the expense: materials of an assembly, the disassembled item of a disassembly."""
    if _assembly(doc):
        return "materials", doc.get("source_warehouse")
    return "products", doc.get("source_warehouse")


def _receipt_rows(doc):
    """(table, warehouse) of the receipt: products of an assembly, components of a disassembly."""
    return ("products" if _assembly(doc) else "materials"), doc.get("target_warehouse")


def _order_warehouse(warehouse) -> bool:
    return bool(warehouse) and bool(frappe.db.get_value("Business Unit", warehouse, "use_order_scheme"))


def _variant(row):
    return row.get("item_variant") or None


def _own_filter(doc, conditions, values, moment=False):
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=DOCTYPE)
    if moment and doc.get("posting_date"):
        # the stock as it was at the moment of the document, not with the later movements (T-2562)
        conditions.append(
            "(`posting_date` < %(moment_date)s OR (`posting_date` = %(moment_date)s AND `posting_time` <= %(moment_time)s))"
        )
        values.update(moment_date=doc.posting_date, moment_time=doc.get("posting_time") or "23:59:59")


def _stock_sums(doc, warehouse, row, order=None, any_order=True):
    """(qty, amount) of the register «Запаси» without the rows of this document.

    `order` reads the reserve of the production order only; with `any_order` False and no `order` the free balance.
    """
    conditions = ["`organization` = %(organization)s", "`warehouse` = %(warehouse)s", "`item` = %(item)s"]
    values = {"organization": doc.get("organization"), "warehouse": warehouse, "item": row.item}
    if _variant(row):
        conditions.append("`item_variant` = %(variant)s")
        values["variant"] = _variant(row)
    else:
        conditions.append("(`item_variant` IS NULL OR `item_variant` = '')")
    if row.get("batch"):
        conditions.append("`batch` = %(batch)s")
        values["batch"] = row.batch
    if order:
        conditions.append("`production_order` = %(order)s")
        values["order"] = order
    elif not any_order:
        conditions.append("(`production_order` IS NULL OR `production_order` = '')")
    _own_filter(doc, conditions, values, moment=True)
    found = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabStock` where {' and '.join(conditions)}",
        values,
    )
    qty, amount = found[0] if found else (0, 0)
    return _dec(qty), _dec(amount)


def _unit_cost(doc, warehouse, row) -> Decimal:
    """Cost of a base unit before the document: the average of the balance (А15; the month closing makes it final)."""
    qty, amount = _stock_sums(doc, warehouse, row)
    return amount / qty if qty > 0 else Decimal(0)


# ---------------------------------------------------------------- cost of the expense


def expense_costs(doc) -> dict[int, Decimal]:
    """{row number: write-off cost} of the expense rows (materials of an assembly, disassembled item)."""
    table, warehouse = _expense_rows(doc)
    return {no: _base_qty(row) * _unit_cost(doc, warehouse, row) for no, row in _rows(doc, table)}


def expense_total(doc) -> Decimal:
    return sum(expense_costs(doc).values(), Decimal(0))


# ---------------------------------------------------------------- Stock


def stock_rows(doc) -> list[dict]:
    rows = []
    table, warehouse = _expense_rows(doc)
    order = doc.get("production_order") or None
    reserve_left: dict = {}
    for no, row in _rows(doc, table):
        qty = _base_qty(row)
        unit = _unit_cost(doc, warehouse, row)
        reserve = Decimal(0)
        if order and _assembly(doc):
            key = (row.item, _variant(row), row.get("batch"))
            if key not in reserve_left:
                reserve_left[key] = max(_stock_sums(doc, warehouse, row, order=order)[0], Decimal(0))
            reserve = min(qty, reserve_left[key])
            reserve_left[key] -= reserve
        for part_order, part in ((order, reserve), (None, qty - reserve)):
            if part <= 0:
                continue
            rows.append(_stock_row(doc, warehouse, row, no, -part, -part * unit, part_order, "expense"))
    table, warehouse = _receipt_rows(doc)
    for no, row in _rows(doc, table):
        rows.append(
            _stock_row(doc, warehouse, row, no, _base_qty(row), _dec(row.get("amount")), None, "receipt")
        )
    return rows


def _stock_row(doc, warehouse, row, no, qty, amount, order, direction) -> dict:
    return {
        "organization": doc.get("organization"),
        "warehouse": warehouse,
        "item": row.item,
        "item_variant": _variant(row),
        "batch": row.get("batch") or None,
        "customer_order": None,
        "production_order": order,
        "qty": float(qty),
        "amount": _money(amount),
        "direction": direction,
        "line_no": no,
    }


# ---------------------------------------------------------------- bins and order warehouses


def in_warehouses_rows(doc) -> list[dict]:
    """Physical stock: expense of the materials, receipt of the products (not an order warehouse).

    A row without a bin is written with an empty bin, as the receipt, the shipment and the retail documents do for a
    warehouse without addressable storage (docs/склад/регістр-запаси-на-складах.md): otherwise «Запаси» and «Запаси на
    складах» drift apart on every production in such a warehouse (T-3122).
    """
    rows = []
    for (table, warehouse), sign, direction in (
        (_expense_rows(doc), -1, "expense"),
        (_receipt_rows(doc), 1, "receipt"),
    ):
        if _order_warehouse(warehouse):
            continue
        for no, row in _rows(doc, table):
            rows.append(
                {
                    "organization": doc.get("organization"),
                    "warehouse": warehouse,
                    "bin": row.get("bin") or None,
                    "item": row.item,
                    "item_variant": _variant(row),
                    "batch": row.get("batch") or None,
                    "qty": float(sign * _base_qty(row)),
                    "direction": direction,
                    "line_no": no,
                }
            )
    return rows


def _order_scheme_rows(doc, expense: bool) -> list[dict]:
    """Order warehouse (П12): receipt «до відвантаження» of the materials, «до отримання» of the products."""
    (table, warehouse) = _expense_rows(doc) if expense else _receipt_rows(doc)
    if not _order_warehouse(warehouse):
        return []
    return [
        {
            "organization": doc.get("organization"),
            "warehouse": warehouse,
            "basis_document_type": DOCTYPE,
            "basis_document": doc.name,
            "item": row.item,
            "item_variant": _variant(row),
            "batch": row.get("batch") or None,
            "qty": float(_base_qty(row)),
            "direction": "receipt",
            "line_no": no,
        }
        for no, row in _rows(doc, table)
    ]


# ---------------------------------------------------------------- Work In Progress


def _wip_row(doc, no, element, amount, direction, product=None, variant=None, order="doc") -> dict:
    sign = 1 if direction == "receipt" else -1
    return {
        "organization": doc.get("organization"),
        "department": doc.get("department"),
        "production_order": (doc.get("production_order") or None) if order == "doc" else order,
        "product": product,
        "product_variant": variant,
        "cost_element": element,
        "amount": _money(sign * amount),
        "direction": direction,
        "line_no": no,
    }


def _released_wip(doc) -> dict[str, Decimal]:
    """{element: amount} of the unallocated balance (empty product) of the order that goes to the output."""
    order = doc.get("production_order")
    if not order:
        return {}
    percent = _dec(doc.get("wip_release_percent"))
    found = frappe.db.sql(
        "select `cost_element`, coalesce(sum(`amount`), 0) from `tabWork In Progress` "
        "where `organization` = %s and `production_order` = %s and (`product` is null or `product` = '') "
        "and `cost_element` in %s and not (`registrar_type` = %s and `registrar` = %s) group by `cost_element`",
        (doc.get("organization"), order, RELEASED_ELEMENTS, DOCTYPE, doc.get("name") or ""),
    )
    return {element: _dec(amount) * percent / HUNDRED for element, amount in found if _dec(amount) > 0}


def wip_rows(doc) -> list[dict]:
    if _assembly(doc):
        return _assembly_wip(doc)
    return _disassembly_wip(doc)


def _share(row) -> Decimal:
    return _dec(row.get("cost_share")) / HUNDRED


def _assembly_wip(doc) -> list[dict]:
    rows = []
    materials = expense_total(doc)
    labour = _dec(doc.get("labour_cost"))
    wip = doc.get("labour_source") == "wip"
    released = _released_wip(doc) if wip else {}
    products = [(no, row) for no, row in enumerate(doc.get("products") or [], start=1) if row.get("item")]
    for no, row in products:
        share = _share(row)
        parts = {"materials": materials * share}
        if wip:
            parts.update({element: amount * share for element, amount in released.items()})
        else:
            parts["labour"] = labour * share
        for element, amount in parts.items():
            if amount != 0:
                rows.append(_wip_row(doc, no, element, amount, "receipt", row.item, _variant(row)))
        if wip:
            for element, amount in released.items():
                if amount * share != 0:
                    rows.append(_wip_row(doc, no, element, amount * share, "expense"))
        total = _dec(row.get("amount"))
        accumulated = sum(parts.values(), Decimal(0))
        # the output at the full cost: the elements as accumulated, the rounding rest goes to the materials
        for element, amount in parts.items():
            part = amount + (total - accumulated if element == "materials" else Decimal(0))
            if part != 0:
                rows.append(_wip_row(doc, no, element, part, "expense", row.item, _variant(row)))
    return rows


def _disassembly_wip(doc) -> list[dict]:
    """Receipt of the cost of the disassembled item and of the labour, expense on the components."""
    rows = []
    labour = _dec(doc.get("labour_cost"))
    for no, cost in expense_costs(doc).items():
        row = doc.get("products")[no - 1]
        rows.append(_wip_row(doc, no, "materials", cost, "receipt", row.item, _variant(row)))
    if labour != 0:
        rows.append(_wip_row(doc, 1, "labour", labour, "receipt"))
    for no, row in _rows(doc, "materials"):
        amount = _dec(row.get("amount"))
        if amount != 0:
            rows.append(_wip_row(doc, no, "materials", amount, "expense", row.item, _variant(row)))
    return rows


# ---------------------------------------------------------------- Production Orders Register


def orders_rows(doc) -> list[dict]:
    """Assembly with a production order: expense of the unfulfilled balance by the quantity of the products."""
    if not _assembly(doc) or not doc.get("production_order"):
        return []
    return [
        {
            "organization": doc.get("organization"),
            "production_order": doc.production_order,
            "item": row.item,
            "item_variant": _variant(row),
            "qty": -float(_base_qty(row)),
            "direction": "expense",
            "line_no": no,
        }
        for no, row in _rows(doc, "products")
    ]


# ---------------------------------------------------------------- entry point


def make_movements(doc) -> dict[str, list[dict]]:
    """Rows of every register of the document by the register name."""
    result = {
        STOCK: stock_rows(doc),
        IN_WAREHOUSES: in_warehouses_rows(doc),
        TO_SHIP: _order_scheme_rows(doc, expense=True),
        TO_RECEIVE: _order_scheme_rows(doc, expense=False),
        WIP: wip_rows(doc),
        ORDERS: orders_rows(doc),
    }
    # УП-ВИ-1, УП-ВИ-2: the amounts are those of «Запаси» and «Незавершене виробництво»
    from beeone_app.finance.management_postings import production_entries, production_income_expense

    result["Income Expense"] = production_income_expense(doc, result)
    result["Management Entry"] = production_entries(doc, result)
    return result
