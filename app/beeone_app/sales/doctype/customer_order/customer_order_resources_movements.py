# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: movements of the register «Resource Load Register» (PRD-032).

Source of truth: docs/продажі/замовлення-покупця.md (section «Завантаження ресурсів»). A work order that is not
«Скасоване» writes a receipt per performer row that has a resource or an employee; a sale order writes nothing.
"""

from beeone_app.sales.doctype.customer_order.customer_order_orders_movements import state_group
from beeone_app.sales.doctype.customer_order.customer_order_registry import movements

REGISTER = "Resource Load Register"


@movements(REGISTER)
def resource_load(doc):
    if doc.get("operation_kind") != "work_order" or state_group(doc) == "canceled":
        return []
    return [
        {
            "organization": doc.organization,
            "enterprise_resource": row.get("enterprise_resource") or None,
            "employee": None if row.get("enterprise_resource") else row.get("employee"),
            "load_kind": "work_order",
            "customer_order": doc.name,
            "start": row.get("line_start"),
            "end": row.get("line_end"),
            "hours": float(row.get("hours") or 0),
            "slots": 1,
            "direction": "receipt",
        }
        for row in doc.get("performers") or []
        if row.get("enterprise_resource") or row.get("employee")
    ]
