# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Stock Reservation document, «Резервування запасів» (SKL-053): structure, numbering, rights.

Header and row behavior is in stock_reservation_form.py (SKL-054); checks and posting are added by SKL-055, SKL-056.
This module also holds the free / reserved balance of А22 used by the form.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "РЗ"


class StockReservation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user


# ---------------------------------------------------------------- А22: free and reserved balance


def _text(value):
    return value or ""


def _register_qty(doc, row, customer_order=None, production_order=None, reserved_any=False, date=None):
    """Sum of `qty` of the register «Stock» for the position (warehouse, item, variant, batch) of a row, in base units.

    `reserved_any` takes every row with an order; otherwise the orders are matched exactly (empty = free).
    """
    warehouse, item = doc.get("warehouse"), row.get("item")
    if not warehouse or not item:
        return 0.0
    where = ["`warehouse` = %s", "`item` = %s"]
    values = [warehouse, item]
    if doc.get("organization"):
        where.append("`organization` = %s")
        values.append(doc.get("organization"))
    for field in ("item_variant", "batch"):
        where.append(f"coalesce(`{field}`, '') = %s")
        values.append(_text(row.get(field)))
    if reserved_any:
        where.append("(coalesce(`customer_order`, '') <> '' or coalesce(`production_order`, '') <> '')")
    else:
        where.append("coalesce(`customer_order`, '') = %s")
        where.append("coalesce(`production_order`, '') = %s")
        values.extend([_text(customer_order), _text(production_order)])
    if date:
        where.append("`posting_date` <= %s")
        values.append(date)
    result = frappe.db.sql(f"select sum(`qty`) from `tabStock` where {' and '.join(where)}", values)  # noqa: S608
    return float(result[0][0] or 0) if result else 0.0


def _balance_date(doc):
    return str(doc.get("posting_date") or "")[:10] or None


def _factor(row):
    return float(row.get("conversion_factor") or 1) or 1.0


def free_qty_base(doc, row):
    """А22: free balance — the register rows with an empty customer order and an empty production order."""
    return _register_qty(doc, row, date=_balance_date(doc))


def reserved_qty_base(doc, row):
    """А22: reserved under `order_from` / `production_order_from`; the sum of all reserves when both are empty."""
    order, production = row.get("order_from"), row.get("production_order_from")
    date = _balance_date(doc)
    if order or production:
        return _register_qty(doc, row, customer_order=order, production_order=production, date=date)
    return _register_qty(doc, row, reserved_any=True, date=date)


def source_qty_base(doc, row):
    """Balance of the source of the row (А23): the reserve under the source order, the free balance when it is empty."""
    if row.get("order_from") or row.get("production_order_from"):
        return reserved_qty_base(doc, row)
    return free_qty_base(doc, row)


def unit_factor(row):
    """Conversion factor of the unit of the row: «Item UOM» gives its factor, the base unit is 1."""
    if row.get("uom_doctype") == "Item UOM" and row.get("uom"):
        return float(frappe.db.get_value("Item UOM", row.get("uom"), "conversion_factor") or 1) or 1.0
    return 1.0
