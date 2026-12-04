# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: movements of the register «Payment Calendar» (PRD-032).

Source of truth: docs/продажі/замовлення-покупця.md (section «Платіжний календар»). A receipt (expected income) per row
of the payment calendar when the order is not «Скасоване» and uses the calendar. The register has no balance control.
The register «Invoices for Payment Register» is not written by the order.
"""

import frappe

from beeone_app.company.settings import get_setting
from beeone_app.sales.doctype.customer_order.customer_order_orders_movements import state_group
from beeone_app.sales.doctype.customer_order.customer_order_registry import movements

REGISTER = "Payment Calendar"


def _base_amount(doc, amount) -> float:
    """round(amount × exchange_rate / exchange_multiplicity, 2): the amount in the accounting currency."""
    rate = float(doc.get("exchange_rate") or 1)
    multiplicity = int(doc.get("exchange_multiplicity") or 1)
    return round(float(amount or 0) * rate / multiplicity, 2)


@movements(REGISTER)
def payment_calendar(doc):
    if state_group(doc) == "canceled" or not doc.get("use_payment_calendar"):
        return []
    rows = [row for row in doc.get("payment_calendar") or [] if row.get("payment_date")]
    if not rows:
        return []
    cash_flow_item = get_setting("cash_flow_item_customer_receipts")
    if not cash_flow_item:
        frappe.throw("Не задано статтю надходжень від покупців")
    return [
        {
            "payment_date": row.payment_date,
            "organization": doc.organization,
            "direction": "receipt",
            "cash_flow_item": cash_flow_item,
            "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"),
            "planning_document_type": doc.doctype,
            "planning_document": doc.name,
            "currency": doc.currency,
            "amount_currency": round(float(row.get("payment_amount") or 0), 2),
            "amount": _base_amount(doc, row.get("payment_amount")),
            "movement": "receipt",
        }
        for row in rows
    ]
