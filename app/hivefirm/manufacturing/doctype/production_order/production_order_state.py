# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Production Order: `produced_qty` and automatic states by the posted Production documents (А3)."""

import frappe
from frappe.utils import flt

AUTOMATIC = ("planned", "in_progress", "completed")


def refresh(doc, method=None):
    """After posting / cancelling a Production: `produced_qty` of the order rows, state «У виробництві» / «Виконано»."""
    order = doc.get("production_order")
    if not order or (doc.get("operation_kind") or "assembly") != "assembly":
        return
    rows = frappe.get_all(
        "Production Order Item", filters={"parent": order, "parenttype": "Production Order"},
        fields=["name", "item", "item_variant", "qty", "conversion_factor"], order_by="idx asc",
    )
    output = frappe.db.sql(
        "select p.item, p.item_variant, sum(p.qty * coalesce(nullif(p.conversion_factor, 0), 1)) "
        "from `tabProduction Product` p join `tabProduction` d on d.name = p.parent "
        "where d.production_order = %s and d.docstatus = 1 and coalesce(d.operation_kind, 'assembly') = 'assembly' "
        "group by p.item, p.item_variant",
        order,
    )
    left = {(item, variant or None): flt(qty) for item, variant, qty in output}
    done = True
    for row in rows:
        key = (row.item, row.item_variant or None)
        factor = flt(row.conversion_factor) or 1
        produced = min(left.get(key, 0), flt(row.qty) * factor) if row is not rows[-1] else left.get(key, 0)
        left[key] = left.get(key, 0) - produced
        produced_qty = produced / factor
        frappe.db.set_value("Production Order Item", row.name, "produced_qty", produced_qty, update_modified=False)
        done = done and produced_qty >= flt(row.qty)
    produced_any = any(v > 0 for v in (flt(x[2]) for x in output))
    state = frappe.db.get_value("Production Order", order, "state")
    if state not in AUTOMATIC:
        return
    new = "completed" if rows and done else "in_progress" if produced_any else "planned"
    if new != state:
        frappe.db.set_value("Production Order", order, "state", new, update_modified=False)
