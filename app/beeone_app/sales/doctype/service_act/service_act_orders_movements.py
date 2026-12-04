# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: movements of the register «Замовлення покупців» (PRD-094).

Source of truth: docs/продажі/акт-виконаних-робіт.md («Рухи по регістрах › Замовлення покупців»). Expense of
`qty × conversion_factor` for every row with `row_order`, by (organization, order, item, item variant); equal keys
are collapsed; `shipment_date` is taken from the order. There is no balance control here (an excess is only the
warning of PRD-093).
"""

from decimal import Decimal

import frappe

from beeone_app.sales.doctype.service_act.service_act_registry import movements
from beeone_app.sales.doctype.service_act.service_act_sales_movements import ORDERS, base_qty, service_rows


@movements(ORDERS)
def orders_movements(doc):
    collapsed: dict = {}
    for row in service_rows(doc):
        order = row.get("row_order")
        qty = base_qty(row)
        if not order or qty == 0:
            continue
        key = (order, row.item, row.get("item_variant") or None)
        if key not in collapsed:
            collapsed[key] = {
                "organization": doc.get("organization"),
                "customer_order": order,
                "item": row.item,
                "item_variant": row.get("item_variant") or None,
                "qty": Decimal(0),
                "shipment_date": frappe.db.get_value("Customer Order", order, "shipment_date"),
                "direction": "expense",
            }
        collapsed[key]["qty"] += qty
    return [{**record, "qty": -float(record["qty"])} for record in collapsed.values()]
