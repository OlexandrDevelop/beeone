"""PRD-176: indicators of the report «Аналіз замовлень покупців» (ordered, shipped, paid, overdue).

Source of truth: docs/продажі/звіт-аналіз-замовлень.md (sections «Колонки (показники)», «Відкриті питання»).
Paid amounts come from the Customer Settlements register (the payment calendar only gives the payment date).
"""

import frappe
from frappe.utils import flt, getdate, nowdate

from hivefirm.company import currency_rates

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


def _order_doc(order):
    if isinstance(order, str):
        return frappe.db.get_value(
            ORDER, order, ["name", "document_amount", "order_state", "shipment_date", "currency"], as_dict=True
        ) or frappe._dict(name=order)
    return frappe._dict(order)


def order_quantities(order_name) -> tuple:
    """(ordered, shipped): receipts and expenses of the register by the order; the closing expense of the order itself is not a shipment."""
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
    rows = frappe.get_all(
        SALES_REGISTER, filters={"customer_order": order_name}, fields=["amount", "vat_amount"], limit_page_length=0
    )
    return flt(sum(flt(r.get("amount")) + flt(r.get("vat_amount")) for r in rows), MONEY_PRECISION)


def paid_amount(order_name) -> float:
    """Payments by the order: credit side of Customer Settlements (advance received, debt repaid) of money documents.

    Refunds to the customer (the opposite side) reduce the paid amount.
    """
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
