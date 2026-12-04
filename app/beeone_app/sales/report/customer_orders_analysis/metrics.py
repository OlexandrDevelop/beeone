"""PRD-176: indicators of the report «Аналіз замовлень покупців» (ordered, shipped, paid, overdue).

Source of truth: docs/продажі/звіт-аналіз-замовлень.md (sections «Колонки (показники)», «Відкриті питання»).
Paid amounts come from the Customer Settlements register (the payment calendar only gives the payment date).
"""

import frappe
from frappe.utils import flt, getdate, nowdate

from beeone_app.company import currency_rates

ORDERS_REGISTER = "Customer Orders Register"
SALES_REGISTER = "Sales Register"
SETTLEMENTS = "Customer Settlements"
ORDER = "Customer Order"
STATE = "Customer Order State"
RECEIPT_DOCUMENTS = ("Cash Receipt", "Bank Receipt", "Card Payment")
REFUND_DOCUMENTS = ("Cash Payment", "Bank Payment")
QTY_PRECISION = 3
MONEY_PRECISION = 2
MONEY_FIELDS = ("order_amount", "shipped_amount", "paid_amount", "unpaid_amount")
SUM_FIELDS = ("order_amount", "ordered_qty", "shipped_qty", "unshipped_qty", "shipped_amount", "paid_amount", "unpaid_amount")


def percent(part, whole):
    """part / whole × 100 rounded to 0.1; empty (None) when the whole is zero."""
    if not flt(whole):
        return None
    return flt(flt(part) / flt(whole) * 100, 1)


# ---- prefetch: the indicators of all the orders of a report by a few grouped queries (not five per order)

def prefetch(names):
    """Read the registers, the orders and the states of `names` at once for the request; metrics() uses them."""
    names = [n for n in dict.fromkeys(names) if n]
    cache = {"docs": {}, "quantities": {}, "shipped": {}, "paid": {}, "states": {}}
    if names:
        for doc in frappe.get_all(ORDER, filters={"name": ["in", names]},
                                  fields=["name", "document_amount", "order_state", "shipment_date", "currency"],
                                  limit_page_length=0):
            cache["docs"][doc.name] = doc
        quantities = {n: [0.0, 0.0] for n in names}
        for row in frappe.get_all(ORDERS_REGISTER, filters={"customer_order": ["in", names]},
                                  fields=["customer_order", "qty", "registrar_type"], limit_page_length=0):
            qty = flt(row.qty)
            if qty > 0:
                quantities[row.customer_order][0] += qty
            elif row.registrar_type != ORDER:
                quantities[row.customer_order][1] -= qty
        cache["quantities"] = {n: (flt(o, QTY_PRECISION), flt(sh, QTY_PRECISION)) for n, (o, sh) in quantities.items()}
        shipped = dict.fromkeys(names, 0.0)
        for row in frappe.get_all(SALES_REGISTER, filters={"customer_order": ["in", names]},
                                  fields=["customer_order", "amount", "vat_amount"], limit_page_length=0):
            shipped[row.customer_order] += flt(row.amount) + flt(row.vat_amount)
        cache["shipped"] = {n: flt(v, MONEY_PRECISION) for n, v in shipped.items()}
        paid = dict.fromkeys(names, 0.0)
        for row in frappe.get_all(SETTLEMENTS, filters={
            "customer_order": ["in", names],
            "settlement_type": ["in", ["advance", "debt"]],
            "registrar_type": ["in", [*RECEIPT_DOCUMENTS, *REFUND_DOCUMENTS]],
        }, fields=["customer_order", "amount", "direction", "settlement_type"], limit_page_length=0):
            credit = (row.settlement_type == "advance") == (row.direction == "receipt")
            paid[row.customer_order] += abs(flt(row.amount)) * (1 if credit else -1)
        cache["paid"] = {n: flt(v, MONEY_PRECISION) for n, v in paid.items()}
    for state in frappe.get_all(STATE, fields=["name", "state_group", "color"], limit_page_length=0):
        cache["states"][state.name] = (state.state_group, state.color)
    frappe.local.hf_order_metrics = cache
    return cache


class prefetched:
    """`with prefetched(names):` — the indicators of the orders by grouped queries inside the block only."""

    def __init__(self, names):
        self.names = names

    def __enter__(self):
        return prefetch(self.names)

    def __exit__(self, *exc):
        frappe.local.hf_order_metrics = None


def _cached(part, key):
    cache = getattr(frappe.local, "hf_order_metrics", None)
    if cache and key in cache[part]:
        return True, cache[part][key]
    return False, None


def _order_doc(order):
    if isinstance(order, str):
        hit, doc = _cached("docs", order)
        if hit:
            return doc
        return frappe.db.get_value(
            ORDER, order, ["name", "document_amount", "order_state", "shipment_date", "currency"], as_dict=True
        ) or frappe._dict(name=order)
    return frappe._dict(order)


def order_quantities(order_name) -> tuple:
    """(ordered, shipped): receipts and expenses of the register by the order; the closing expense of the order itself is not a shipment."""
    hit, value = _cached("quantities", order_name)
    if hit:
        return value
    rows = frappe.get_all(
        ORDERS_REGISTER,
        filters={"customer_order": order_name},
        fields=["qty", "registrar_type"],
        limit_page_length=0,
    )
    ordered = shipped = 0.0
    for row in rows:
        qty = flt(row.get("qty"))
        if qty > 0:
            ordered += qty
        elif row.get("registrar_type") != ORDER:
            shipped -= qty
    return flt(ordered, QTY_PRECISION), flt(shipped, QTY_PRECISION)


def shipped_amount(order_name) -> float:
    """Σ (amount + vat_amount) of the Sales Register by the order, returns (negative) included."""
    hit, value = _cached("shipped", order_name)
    if hit:
        return value
    rows = frappe.get_all(
        SALES_REGISTER, filters={"customer_order": order_name}, fields=["amount", "vat_amount"], limit_page_length=0
    )
    return flt(sum(flt(r.get("amount")) + flt(r.get("vat_amount")) for r in rows), MONEY_PRECISION)


def paid_amount(order_name) -> float:
    """Payments by the order: credit side of Customer Settlements (advance received, debt repaid) of money documents.

    Refunds to the customer (the opposite side) reduce the paid amount.
    """
    hit, value = _cached("paid", order_name)
    if hit:
        return value
    rows = frappe.get_all(
        SETTLEMENTS,
        filters={
            "customer_order": order_name,
            "settlement_type": ["in", ["advance", "debt"]],
            "registrar_type": ["in", [*RECEIPT_DOCUMENTS, *REFUND_DOCUMENTS]],
        },
        fields=["amount", "direction", "settlement_type", "registrar_type"],
        limit_page_length=0,
    )
    total = 0.0
    for row in rows:
        # credit turnover: advance comes in as a receipt, debt goes out as an expense
        credit = (row.settlement_type == "advance") == (row.direction == "receipt")
        total += abs(flt(row.amount)) * (1 if credit else -1)
    return flt(total, MONEY_PRECISION)


def state_info(state):
    """(state_group, color) of the order state."""
    if not state:
        return None, None
    hit, value = _cached("states", state)
    if hit:
        return value
    value = frappe.db.get_value(STATE, state, ["state_group", "color"])
    return tuple(value) if value else (None, None)


def overdue_days(shipment_date, unshipped_qty, today=None):
    """Days after `shipment_date` while something is unshipped; None otherwise."""
    if not shipment_date or flt(unshipped_qty, QTY_PRECISION) <= 0:
        return None
    days = (getdate(today or nowdate()) - getdate(shipment_date)).days
    return days if days > 0 else None


def metrics(order, today=None) -> dict:
    """All indicators of one order (a name or a row with `name`, `document_amount`, `order_state`, `shipment_date`)."""
    doc = _order_doc(order)
    group, color = state_info(doc.get("order_state"))
    ordered, shipped = order_quantities(doc.name)
    unshipped = 0.0 if group == "completed" else flt(ordered - shipped, QTY_PRECISION)
    order_amount = flt(doc.get("document_amount"), MONEY_PRECISION)
    paid = paid_amount(doc.name)
    return {
        "order": doc.name,
        "order_amount": order_amount,
        "order_state": doc.get("order_state"),
        "state_color": color,
        "ordered_qty": ordered,
        "shipped_qty": shipped,
        "unshipped_qty": unshipped,
        "shipped_percent": percent(shipped, ordered),
        "shipped_amount": shipped_amount(doc.name),
        "paid_amount": paid,
        "paid_percent": percent(paid, order_amount),
        "unpaid_amount": max(flt(order_amount - paid, MONEY_PRECISION), 0.0),
        "shipment_date": doc.get("shipment_date"),
        "overdue_days": overdue_days(doc.get("shipment_date"), unshipped, today),
    }


def group_totals(rows) -> dict:
    """Totals of a group: sums, percents from the sums, min `shipment_date`, max `overdue_days`."""
    rows = list(rows)
    total = {field: flt(sum(flt(r.get(field)) for r in rows), 3 if field.endswith("_qty") else MONEY_PRECISION) for field in SUM_FIELDS}
    total["shipped_percent"] = percent(total["shipped_qty"], total["ordered_qty"])
    total["paid_percent"] = percent(total["paid_amount"], total["order_amount"])
    dates = [getdate(r["shipment_date"]) for r in rows if r.get("shipment_date")]
    total["shipment_date"] = min(dates) if dates else None
    days = [r["overdue_days"] for r in rows if r.get("overdue_days") is not None]
    total["overdue_days"] = max(days) if days else None
    return total


def convert(rows, currency, today=None) -> list:
    """Display currency: money figures at the rate of today (accounting currency → `currency`); quantities, percents unchanged."""
    if not currency:
        return rows
    rate = currency_rates.require_rate(currency, today or nowdate())
    factor = flt(rate["multiplicity"]) / flt(rate["rate"])
    for row in rows:
        for field in MONEY_FIELDS:
            if row.get(field) is not None:
                row[field] = flt(flt(row[field]) * factor, MONEY_PRECISION)
    return rows
