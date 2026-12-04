# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Cost of the issue of stock (SKL-019): the average of the month and FIFO by layers.

One place for all documents that take stock out (write-off, transfer, return to a supplier).
The method is the `cost_method` of the accounting policy of the organization on the date of the document.
The final FIFO cost by layers is set by the month closing (finance); here it is an estimate at posting time.
"""

from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import flt, get_datetime, getdate

from beeone_app.company import policy
from beeone_app.core import balances as core_balances

REGISTER = "Stock"
AVERAGE_MONTH = "average_month"
FIFO = "fifo"
KEY_DIMENSIONS = (
    "organization",
    "warehouse",
    "item",
    "item_variant",
    "batch",
    "customer_order",
    "production_order",
)
FIFO_DIMENSIONS = ("organization", "warehouse", "item", "item_variant", "customer_order")


def _round(value):
    """Round to 0.01, half up."""
    return float(Decimal(repr(flt(value, 9))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _on_date(moment):
    if isinstance(moment, datetime | date):
        return getdate(moment)
    return getdate(moment) if moment else getdate()


def cost_method(organization, moment=None):
    """The cost method of the accounting policy of the organization on `moment` (slice last)."""
    values = policy.last_values(organization, _on_date(moment))
    return (values or {}).get("cost_method") or AVERAGE_MONTH


def _stamp(value, time_value):
    """Date and time of a register row as one datetime."""
    if isinstance(time_value, time):
        clock = time_value
    elif time_value is None or time_value == "":
        clock = time()
    else:
        clock = get_datetime(f"2000-01-01 {time_value}").time()
    return datetime.combine(getdate(value), clock)


def _upper_bound(moment):
    """The moment as a datetime; a bare date means the end of that day."""
    if moment is None or moment == "":
        return None
    if isinstance(moment, datetime):
        return moment
    if isinstance(moment, date):
        return datetime.combine(moment, time.max)
    value = get_datetime(moment)
    if isinstance(moment, str) and len(moment.strip()) <= 10:
        return datetime.combine(value.date(), time.max)
    return value


def _key(organization, warehouse, item, item_variant, batch, customer_order):
    return {
        "organization": organization,
        "warehouse": warehouse,
        "item": item,
        "item_variant": item_variant or None,
        "batch": batch or None,
        "customer_order": customer_order or None,
        "production_order": None,
    }


def _average(key, qty_base):
    """Average cost by the current balance of the exact key of the register «Stock»."""
    filters = {d: v for d, v in key.items() if v}
    rows = core_balances.current_balance(REGISTER, filters=filters, resources=["qty", "amount"])
    exact = [r for r in rows if all((r.get(d) or None) == (key.get(d) or None) for d in KEY_DIMENSIONS)]
    qty = sum(flt(r.get("qty")) for r in exact)
    amount = sum(flt(r.get("amount")) for r in exact)
    if qty <= 0 or qty_base <= 0:
        return 0.0
    if qty_base >= qty:
        # the whole balance: all the amount, no remainder of rounding
        return _round(amount)
    return _round(qty_base * amount / qty)


def _fifo(key, qty_base, moment):
    """Cost of the oldest layers: the receipts of the key in order, earlier issues eat the oldest of them."""
    filters = {d: key[d] for d in FIFO_DIMENSIONS if key[d]}
    fields = ["qty", "amount", "posting_date", "posting_time", "creation", *FIFO_DIMENSIONS]
    rows = frappe.get_all(REGISTER, filters=filters, fields=fields, limit_page_length=0)
    rows = [r for r in rows if all((r.get(d) or None) == (key[d] or None) for d in FIFO_DIMENSIONS)]
    limit = _upper_bound(moment)
    ordered = sorted(rows, key=lambda r: (_stamp(r.get("posting_date"), r.get("posting_time")), r.get("creation")))
    if limit is not None:
        ordered = [r for r in ordered if _stamp(r.get("posting_date"), r.get("posting_time")) <= limit]

    receipts = [r for r in ordered if flt(r.get("qty")) > 0]
    eaten = sum(-flt(r.get("qty")) for r in ordered if flt(r.get("qty")) < 0)

    total = 0.0
    left = qty_base
    for receipt in receipts:
        qty = flt(receipt.get("qty"))
        amount = flt(receipt.get("amount"))
        if eaten >= qty:
            eaten -= qty
            continue
        available = qty - eaten
        share_amount = amount * available / qty
        eaten = 0.0
        if left >= available:
            total += share_amount
            left -= available
        else:
            total += left * amount / qty
            left = 0.0
        if left <= 0:
            break
    return _round(total)


def issue_cost(
    organization,
    warehouse,
    item,
    qty_base,
    moment,
    item_variant="",
    batch="",
    customer_order="",
    method=None,
):
    """Cost of `qty_base` of the item taken out of the warehouse, in the accounting currency, rounded to 0.01.

    `method` is `average_month` or `fifo`; by default the cost method of the accounting policy of the
    organization on `moment`. FIFO with a batch uses the batch as the layer (the average of the batch);
    without a batch the receipts of the key are taken from the oldest. A filled `customer_order` means
    the reserve of that order: the same logic over the key with the order.
    """
    qty_base = flt(qty_base)
    if qty_base <= 0:
        return 0.0
    method = method or cost_method(organization, moment)
    key = _key(organization, warehouse, item, item_variant, batch, customer_order)
    if method == FIFO and not key["batch"]:
        return _fifo(key, qty_base, moment)
    return _average(key, qty_base)
