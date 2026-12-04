# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: the set (item type «Набір») in a row is split into its components when the document is posted (NOM-06).

Source of truth: docs/номенклатура/набори.md (Призначення, «Правило розкладу набору»): the base quantity of a component
is `qty рядка × conversion_factor рядка × (qty компонента × conversion_factor компонента)`; the registers of stock follow
the components, the register «Продажі» takes the amount of the set split by `cost_share` of the components (without it —
in proportion to the prices of the components of the price type of the document). The row of the document stays one.
"""

from decimal import Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing


def is_bundle(row) -> bool:
    return bool(row.get("item")) and frappe.db.get_value("Item", row.item, "item_type") == "bundle"


def components(row):
    """Virtual rows of the components of the set of the row (the row itself when it is not a set)."""
    if not is_bundle(row):
        return [row]
    bundle_base = pricing._dec(row.get("qty")) * pricing._dec(row.get("conversion_factor") or 1)
    lines = frappe.get_all(
        "Item Bundle Item",
        filters={"parent": row.item, "parenttype": "Item Bundle"},
        fields=["component", "item_variant", "qty", "uom", "conversion_factor", "cost_share"],
        order_by="idx asc",
    )
    if not lines:
        return [row]
    result = []
    for line in lines:
        part = frappe._dict(row.as_dict() if hasattr(row, "as_dict") else dict(row))
        part.update(
            item=line.component,
            item_variant=line.item_variant or None,
            batch=None,
            bin=None,
            uom=line.uom,
            conversion_factor=float(line.conversion_factor or 1),
            qty=float(bundle_base * pricing._dec(line.qty or 1)),
            cost_share=line.cost_share,
            bundle_row=row,
        )
        result.append(part)
    return result


def _weights(doc, parts):
    """Share of every component in the amount of the set: `cost_share`, else the price of the component × its quantity."""
    shares = [pricing._dec(part.get("cost_share")) for part in parts]
    if shares and all(part.get("cost_share") not in (None, "") for part in parts) and sum(shares) > 0:
        return shares
    weights = []
    for part in parts:
        try:
            price, _warning = pricing.price_for_row(doc, part)
        except Exception:
            price = 0
        weights.append(pricing._dec(price) * pricing._dec(part.qty) * pricing._dec(part.conversion_factor or 1))
    return weights if sum(weights) > 0 else [Decimal(1)] * len(parts)


def split(doc, row, value, parts=None):
    """The value (amount, VAT …) of the set row split between its components: [Decimal, …] summing up to `value`."""
    parts = parts or components(row)
    weights = _weights(doc, parts)
    total = sum(weights)
    value = pricing._dec(value)
    result = [(value * weight / total).quantize(Decimal("0.01")) for weight in weights]
    if result:
        result[-1] += value - sum(result)
    return result
