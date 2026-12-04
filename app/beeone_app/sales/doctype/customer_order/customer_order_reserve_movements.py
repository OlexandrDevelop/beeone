# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: movements of the register «Stock» — reserve under the order (PRD-031).

Source of truth: docs/продажі/замовлення-покупця.md (section «Запаси — резерв») and docs/склад/регістр-запаси.md.
Two rows per row with a reserve: an expense from the free balance (no order) and a receipt into the reserve (this order),
in base units, the amount is 0. The states «Скасоване» and «Завершене» release the reserve.
The control of the free balance is `beeone_app.inventory.balances.check_stock` (called from `check_balances`).
"""

from decimal import Decimal

from beeone_app.sales.doctype.customer_order.customer_order_orders_movements import (
    _base_qty,
    reserve_lines,
    state_group,
)
from beeone_app.sales.doctype.customer_order.customer_order_registry import movements

REGISTER = "Stock"


@movements(REGISTER)
def reserve(doc):
    if state_group(doc) in ("canceled", "completed"):
        return []
    collapsed: dict = {}
    for row in reserve_lines(doc):
        key = (row.item, row.get("item_variant") or None, row.get("batch") or None)
        collapsed[key] = collapsed.get(key, Decimal(0)) + _base_qty(row, "reserve")
    rows = []
    for (item, variant, batch), qty in collapsed.items():
        base = {
            "organization": doc.organization,
            "warehouse": doc.reserve_warehouse,
            "item": item,
            "item_variant": variant,
            "batch": batch,
            "amount": 0,
        }
        rows.append({**base, "customer_order": None, "qty": -float(qty), "direction": "expense"})
        rows.append({**base, "customer_order": doc.name, "qty": float(qty), "direction": "receipt"})
    return rows
