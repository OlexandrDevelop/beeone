"""PRD-177: drill-down of the report «Аналіз замовлень покупців».

Source of truth: docs/продажі/звіт-аналіз-замовлень.md (section «Розшифровка»).
Order → its form; «Відвантажено» → shipment documents (invoices, acts); «Оплачено» → payment documents.
"""

import frappe

from beeone_app.sales.report.customer_orders_analysis import metrics as order_metrics

ORDER = order_metrics.ORDER


def drill_order(order_name) -> list:
    """Route of the order form."""
    return ["Form", ORDER, order_name]


def _documents(doctype, filters, order_by=None) -> list:
    """Distinct (document type, name) of the register rows, each with its form route."""
    rows = frappe.get_all(
        doctype, filters=filters, fields=["registrar_type", "registrar"], order_by=order_by, limit_page_length=0
    )
    result, seen = [], set()
    for row in rows:
        key = (row.registrar_type, row.registrar)
        if row.registrar and key not in seen:
            seen.add(key)
            result.append({"doctype": row.registrar_type, "name": row.registrar,
                           "route": ["Form", row.registrar_type, row.registrar]})
    return result


def drill_shipped(order_name) -> list:
    """Documents that shipped the order: expenses of the Customer Orders register except the order's own closing."""
    return _documents(
        order_metrics.ORDERS_REGISTER,
        {"customer_order": order_name, "qty": ["<", 0], "registrar_type": ["!=", ORDER]},
    )


def drill_paid(order_name) -> list:
    """Payment documents of the order (money documents of the advance/debt settlements)."""
    return _documents(
        order_metrics.SETTLEMENTS,
        {
            "customer_order": order_name,
            "settlement_type": ["in", ["advance", "debt"]],
            "registrar_type": ["in", [*order_metrics.RECEIPT_DOCUMENTS, *order_metrics.REFUND_DOCUMENTS]],
        },
    )


def drill(column, order_name):
    """Result of a double click: the order form for `order`, document lists for `shipped_qty`/`shipped_amount`/`paid_amount`."""
    if column in ("shipped_qty", "shipped_amount"):
        return drill_shipped(order_name)
    if column == "paid_amount":
        return drill_paid(order_name)
    return drill_order(order_name)
