# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Thin layer between the retail subsystem and the stock subsystem (ROZ-076).

Source of truth: docs/роздріб/чек.md (Поведінка полів › ТЧ Запаси › Характеристика, Партія; ТЧ Серійні номери),
docs/склад/регістр-запаси.md, docs/склад/регістр-серійні-номери.md, docs/номенклатура/партії.md.
"""

from decimal import Decimal

import frappe

from beeone_app.inventory import stock_queries

IN_WAREHOUSES = "Stock In Warehouses"


def _balances_by_batch(warehouse, item, variant):
    """{batch: balance} of the batches of the item (and the variant) on the warehouse."""
    conditions = ["`warehouse` = %(warehouse)s", "`item` = %(item)s", "`batch` IS NOT NULL", "`batch` != ''"]
    values = {"warehouse": warehouse, "item": item}
    if variant:
        conditions.append("`item_variant` = %(variant)s")
        values["variant"] = variant
    else:
        conditions.append("(`item_variant` IS NULL OR `item_variant` = '')")
    rows = frappe.db.sql(
        f"select `batch`, sum(`qty`) from `tab{IN_WAREHOUSES}` where {' and '.join(conditions)} group by `batch`",  # noqa: S608
        values,
    )
    return {batch: Decimal(str(qty or 0)) for batch, qty in rows}


def _age(batch):
    meta = frappe.db.get_value("Item Batch", batch, ["manufacturing_date", "creation"], as_dict=True)
    return str((meta.manufacturing_date or meta.creation) if meta else "")


def batches_with_stock(warehouse, item, variant=None):
    """Batches with a positive balance on the warehouse, the oldest first."""
    if not warehouse or not item:
        return []
    found = [(_age(batch), batch) for batch, qty in _balances_by_batch(warehouse, item, variant).items() if qty > 0]
    return [batch for _age_, batch in sorted(found)]


def fifo_batch(warehouse, item, variant=None):
    """The oldest batch with a balance > 0; None when there is none."""
    found = batches_with_stock(warehouse, item, variant)
    return found[0] if found else None


def serials_in_stock(warehouse, item):
    """Serial numbers of the item that are in stock on the warehouse."""
    if not warehouse or not item:
        return []
    return stock_queries.serials_in_stock(warehouse, item)


def stock_balance(warehouse, item, variant=None, batch=None):
    """Physical balance of the item (variant, batch) on the warehouse."""
    conditions = ["`warehouse` = %(warehouse)s", "`item` = %(item)s"]
    values = {"warehouse": warehouse, "item": item}
    for field, value in (("item_variant", variant), ("batch", batch)):
        if value:
            conditions.append(f"`{field}` = %({field})s")
            values[field] = value
        else:
            conditions.append(f"(`{field}` IS NULL OR `{field}` = '')")
    rows = frappe.db.sql(
        f"select sum(`qty`) from `tab{IN_WAREHOUSES}` where {' and '.join(conditions)}",  # noqa: S608
        values,
    )
    return Decimal(str(rows[0][0] or 0)) if rows else Decimal(0)


def uses_fifo(item, organization=None, date=None):
    """The write-off method of the item; an empty one is taken from the accounting policy of the organization."""
    method = frappe.db.get_value("Item", item, "write_off_method")
    if method:
        return method == "fifo"
    if not organization:
        return False
    filters = {"organization": organization}
    if date:
        filters["valid_from"] = ["<=", date]
    return (
        frappe.db.get_value("Accounting Policy", filters, "cost_method", order_by="valid_from desc") == "fifo"
    )
