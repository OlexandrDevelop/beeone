# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Reading functions of the stock registers: bins, pending receipts and shipments, consignment, serial numbers (SKL-018).

The functions read the movement rows, so they do not depend on the totals of the registers.
"""

import frappe
from frappe.beeone import db


def _sum_by(register, group_by, where, values):
    """Rows of (group values..., sum of qty) of the register with the conditions `where` (a list of SQL parts)."""
    table = db.quote("tab" + register)
    columns = ", ".join(db.quote(c) for c in group_by)
    select = f"{columns}, " if columns else ""
    group = f" GROUP BY {columns}" if columns else ""
    condition = " AND ".join(where) if where else "1 = 1"
    return frappe.db.sql(
        f"SELECT {select}SUM({db.quote('qty')}) FROM {table} WHERE {condition}{group}",  # noqa: S608
        values,
    )


def _eq(column, value, alias=""):
    """A condition on a column; an empty value matches both an empty string and NULL."""
    quoted = (alias + "." if alias else "") + db.quote(column)
    if value in (None, ""):
        return f"({quoted} IS NULL OR {quoted} = '')", []
    return f"{quoted} = %s", [value]


def _conditions(filters):
    where, values = [], []
    for column, value in filters:
        part, part_values = _eq(column, value)
        where.append(part)
        values.extend(part_values)
    return where, values


def bin_balance(organization, warehouse, item, bin="", item_variant="", batch="", date=None):
    """Physical balance of an item in a bin of a warehouse; an empty `bin` is «without a bin»."""
    where, values = _conditions(
        [
            ("organization", organization),
            ("warehouse", warehouse),
            ("item", item),
            ("bin", bin),
            ("item_variant", item_variant),
            ("batch", batch),
        ]
    )
    if date:
        where.append(f"{db.quote('posting_date')} <= %s")
        values.append(date)
    rows = _sum_by("Stock In Warehouses", [], where, values)
    return float(rows[0][0] or 0) if rows else 0


def bins_with_stock(warehouse, item):
    """[(bin, qty)] of the bins of a warehouse where the item has a positive balance; '' is «without a bin»."""
    where, values = _conditions([("warehouse", warehouse), ("item", item)])
    rows = _sum_by("Stock In Warehouses", ["bin"], where, values)
    merged = {}
    for bin, qty in rows:
        merged[bin or ""] = merged.get(bin or "", 0) + (qty or 0)
    return [(bin, qty) for bin, qty in merged.items() if qty > 0]


def _pending(register, warehouse):
    where, values = _conditions([("warehouse", warehouse)])
    rows = _sum_by(register, ["basis_document"], where, values)
    return [(basis, qty) for basis, qty in rows if basis and qty and qty > 0]


def pending_receipts(warehouse):
    """[(basis document, qty)] formalized but not yet received at a warehouse, with a balance above zero."""
    return _pending("Stock To Receive", warehouse)


def pending_shipments(warehouse):
    """[(basis document, qty)] placed to ship at a warehouse and not yet shipped, with a balance above zero."""
    return _pending("Stock To Ship", warehouse)


def consignment_balance(kind, counterparty, contract, state=None, item=None):
    """Quantity of the consignment stock; without `state` all states are summed, without `item` all items."""
    where, values = _conditions([("kind", kind), ("counterparty", counterparty), ("contract", contract)])
    if state:
        where.append(f"{db.quote('state')} = %s")
        values.append(state)
    if item:
        where.append(f"{db.quote('item')} = %s")
        values.append(item)
    rows = _sum_by("Consignment Stock", [], where, values)
    return float(rows[0][0] or 0) if rows else 0


def serial_state(serial_number):
    """(state, warehouse, bin) of the latest record of the serial number with qty = 1, or ('unknown', '', '')."""
    table = db.quote("tab" + "Serial Numbers Stock")
    rows = frappe.db.sql(
        f"SELECT {db.quote('state')}, {db.quote('warehouse')}, {db.quote('bin')} FROM {table} "  # noqa: S608
        f"WHERE {db.quote('serial_number')} = %s AND {db.quote('qty')} = 1 "
        f"ORDER BY {db.quote('posting_date')} DESC, {db.quote('posting_time')} DESC, {db.quote('creation')} DESC "
        "LIMIT 1",
        serial_number,
    )
    if not rows:
        return ("unknown", "", "")
    state, warehouse, bin = rows[0]
    return (state or "", warehouse or "", bin or "")


def serials_in_stock(warehouse, item, bin=None):
    """Serial numbers of the item whose balance in the warehouse is positive in the state `in_stock`.

    `bin=None` does not filter by bin, `bin=''` is «without a bin».
    """
    serial = db.quote("tab" + "Serial Number")
    register = db.quote("tab" + "Serial Numbers Stock")
    where = [f"r.{db.quote('state')} = 'in_stock'", f"s.{db.quote('item')} = %s"]
    values = [item]
    part, part_values = _eq("warehouse", warehouse, "r")
    where.append(part)
    values.extend(part_values)
    if bin is not None:
        part, part_values = _eq("bin", bin, "r")
        where.append(part)
        values.extend(part_values)
    rows = frappe.db.sql(
        f"SELECT r.{db.quote('serial_number')} FROM {register} r "  # noqa: S608
        f"JOIN {serial} s ON s.{db.quote('name')} = r.{db.quote('serial_number')} "
        f"WHERE {' AND '.join(where)} "
        f"GROUP BY r.{db.quote('serial_number')} HAVING SUM(r.{db.quote('qty')}) > 0",
        values,
    )
    return [row[0] for row in rows]


def _stock_sums(organization, warehouse, item, item_variant, batch, date, reserved):
    """(qty, amount) of the register «Stock» rows; `reserved` selects the rows with an order (True) or without (False)."""
    where, values = _conditions(
        [
            ("organization", organization),
            ("warehouse", warehouse),
            ("item", item),
            ("item_variant", item_variant),
            ("batch", batch),
        ]
    )
    order = db.quote("customer_order")
    where.append(f"({order} IS NOT NULL AND {order} <> '')" if reserved else f"({order} IS NULL OR {order} = '')")
    if date:
        where.append(f"{db.quote('posting_date')} <= %s")
        values.append(date)
    table = db.quote("tabStock")
    rows = frappe.db.sql(
        f"SELECT SUM({db.quote('qty')}), SUM({db.quote('amount')}) FROM {table} WHERE {' AND '.join(where)}",  # noqa: S608
        values,
    )
    qty, amount = rows[0] if rows else (0, 0)
    return float(qty or 0), float(amount or 0)


def stock_balance(organization, warehouse, item, item_variant="", batch="", date=None):
    """Free and reserved balance of an item in a warehouse (SKL-017).

    Rows without a customer order are the free stock, rows with an order are the reserve.
    """
    free_qty, free_amount = _stock_sums(organization, warehouse, item, item_variant, batch, date, False)
    reserved_qty, reserved_amount = _stock_sums(organization, warehouse, item, item_variant, batch, date, True)
    return {
        "free_qty": free_qty,
        "free_amount": free_amount,
        "reserved_qty": reserved_qty,
        "reserved_amount": reserved_amount,
    }


def free_balance(organization, warehouse, item, item_variant="", batch="", date=None):
    """(qty, amount) of the free stock: what is not reserved for a customer order."""
    return _stock_sums(organization, warehouse, item, item_variant, batch, date, False)


def reserved_by_order(warehouse, item, item_variant="", batch="", date=None):
    """[(customer order, qty)] of the reserve of an item in a warehouse, sorted by order; released reserves are omitted."""
    where, values = _conditions([("warehouse", warehouse), ("item", item)])
    if item_variant:
        part, part_values = _eq("item_variant", item_variant)
        where.append(part)
        values.extend(part_values)
    if batch:
        part, part_values = _eq("batch", batch)
        where.append(part)
        values.extend(part_values)
    order = db.quote("customer_order")
    where.append(f"({order} IS NOT NULL AND {order} <> '')")
    if date:
        where.append(f"{db.quote('posting_date')} <= %s")
        values.append(date)
    rows = _sum_by("Stock", ["customer_order"], where, values)
    return sorted((order, float(qty)) for order, qty in rows if qty and qty > 0)


def average_cost(organization, warehouse, item, item_variant="", batch="", date=None):
    """Average cost of a unit of the free stock; 0 when the free balance is not positive."""
    qty, amount = free_balance(organization, warehouse, item, item_variant, batch, date)
    return amount / qty if qty > 0 else 0


# ---------------------------------------------------------------- stock count (SKL-022)


def _position_filters(organization, warehouse, item, item_variant, batch, bin):
    """Filters of a position; an empty variant, batch or bin (None or '') is not filtered, the item may be None."""
    filters = [("organization", organization), ("warehouse", warehouse)]
    if item:
        filters.append(("item", item))
    for column, value in (("item_variant", item_variant), ("batch", batch), ("bin", bin)):
        if value:
            filters.append((column, value))
    return filters


def item_balance(organization, warehouse, item, item_variant=None, batch=None, bin=None, date=None):
    """Physical balance of an item in a warehouse over all bins; a given variant, batch or bin narrows it.

    Unlike `bin_balance`, an empty `bin` here does not filter (it is «all bins»).
    """
    where, values = _conditions(_position_filters(organization, warehouse, item, item_variant, batch, bin))
    if date:
        where.append(f"{db.quote('posting_date')} <= %s")
        values.append(date)
    rows = _sum_by("Stock In Warehouses", [], where, values)
    return float(rows[0][0] or 0) if rows else 0


def balances_by_position(organization, warehouse, date=None):
    """[(bin, item, item_variant, batch, qty)] of the register «Stock In Warehouses» with a non-zero balance."""
    where, values = _conditions([("organization", organization), ("warehouse", warehouse)])
    if date:
        where.append(f"{db.quote('posting_date')} <= %s")
        values.append(date)
    rows = _sum_by("Stock In Warehouses", ["bin", "item", "item_variant", "batch"], where, values)
    merged = {}
    for bin, item, variant, batch, qty in rows:
        key = (bin or "", item, variant or "", batch or "")
        merged[key] = merged.get(key, 0) + float(qty or 0)
    return sorted((*key, qty) for key, qty in merged.items() if abs(qty) > 1e-9)


def position_average_cost(organization, warehouse, item, item_variant=None, batch=None, date=None):
    """Average cost of a base unit of the register «Stock» (free and reserved together): amount / qty; 0 without a balance."""
    where, values = _conditions(_position_filters(organization, warehouse, item, item_variant, batch, None))
    if date:
        where.append(f"{db.quote('posting_date')} <= %s")
        values.append(date)
    table = db.quote("tabStock")
    rows = frappe.db.sql(
        f"SELECT SUM({db.quote('qty')}), SUM({db.quote('amount')}) FROM {table} WHERE {' AND '.join(where)}",  # noqa: S608
        values,
    )
    qty, amount = rows[0] if rows else (0, 0)
    qty, amount = float(qty or 0), float(amount or 0)
    return amount / qty if qty > 1e-9 else 0


def last_purchase_cost(item, date=None):
    """Price of a base unit by the latest receipt of the register «Purchases Register» (amount / qty); 0 if there is none."""
    where, values = _conditions([("item", item)])
    where.append(f"{db.quote('qty')} > 0")
    if date:
        where.append(f"{db.quote('posting_date')} <= %s")
        values.append(date)
    table = db.quote("tabPurchases Register")
    rows = frappe.db.sql(
        f"SELECT {db.quote('qty')}, {db.quote('amount')} FROM {table} WHERE {' AND '.join(where)} "  # noqa: S608
        f"ORDER BY {db.quote('posting_date')} DESC, {db.quote('posting_time')} DESC, {db.quote('creation')} DESC LIMIT 1",
        values,
    )
    if not rows:
        return 0
    qty, amount = float(rows[0][0] or 0), float(rows[0][1] or 0)
    return amount / qty if qty > 0 else 0
