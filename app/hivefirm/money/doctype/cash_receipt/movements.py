# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-109: movements of the Cash Receipt by «Cash Balance», «Payment Calendar» and «Invoices for Payment Register».

The rows with zero resources are dropped by the platform (FND-006); the registers of the settlements, the advance
holders and the income and expenses are GRO-110 and GRO-111.
"""

import frappe

CUSTOMER_PAYMENT = "customer_payment"
FAR_DATE = "9999-12-31"


def base_amount(doc, amount) -> float:
    """round(amount × exchange_rate / exchange_multiplicity, 2): the amount in the accounting currency."""
    rate = float(doc.get("exchange_rate") or 1)
    multiplicity = int(doc.get("exchange_multiplicity") or 1)
    return round(float(amount or 0) * rate / multiplicity, 2)


def cash_balance_rows(doc) -> list[dict]:
    """One receipt row from the header, always."""
    amount = round(float(doc.get("document_amount") or 0), 2)
    return [
        {
            "organization": doc.organization,
            "cash_kind": "cash",
            "cash_account_type": "Cash Box",
            "cash_account": doc.cash_box,
            "currency": doc.currency,
            "amount_currency": amount,
            "amount": base_amount(doc, amount),
            "cash_flow_item": doc.get("cash_flow_item"),
            "counterparty": doc.get("counterparty"),  # cleared for «from_bank» by the save
            "direction": "receipt",
        }
    ]


def plan_balances(doc, order) -> list[tuple]:
    """The positive rest of the plan of the order by dates: [(payment_date, amount_currency)], the earliest first."""
    from frappe.beeone.registers import query

    rows = query.balance(
        "Payment Calendar",
        at=FAR_DATE,
        filters={"organization": doc.organization, "direction": "receipt", "planning_document": order},
        group_by=["payment_date"],
        resources=["amount_currency"],
    )
    plan = [(frappe.utils.getdate(row["payment_date"]), float(row.get("amount_currency") or 0)) for row in rows]
    return sorted(item for item in plan if item[1] > 0)


def payment_calendar_rows(doc) -> list[dict]:
    """The payment clears the plan of the order from the earliest date with a rest (FIFO); an overpayment stays on
    the last date, or on the document date when there is no plan, and makes the rest negative."""
    from hivefirm.company.settings import get_setting

    if doc.get("operation_kind") != CUSTOMER_PAYMENT or not get_setting("plan_payment_in_orders"):
        return []
    orders = {}
    for row in doc.get("payment_details") or []:
        if not row.get("order"):
            continue
        key = (row.get("order_type"), row.order)
        group = orders.setdefault(key, {"contract": row.get("contract"), "amount": 0.0})
        group["amount"] += float(row.get("payment_amount") or 0)
    result = []
    for (order_type, order), group in orders.items():
        left = round(group["amount"], 2)
        parts = []
        last_date = doc.posting_date
        for date, rest in plan_balances(doc, order):
            last_date = date
            part = min(left, round(rest, 2))
            if part > 0:
                parts.append((date, part))
                left = round(left - part, 2)
            if left <= 0:
                break
        if left > 0:
            parts.append((last_date, left))
        for date, part in parts:
            result.append(
                {
                    "payment_date": date,
                    "organization": doc.organization,
                    "direction": "receipt",
                    "cash_flow_item": doc.get("cash_flow_item"),
                    "counterparty": doc.get("counterparty"),
                    "contract": group["contract"],
                    "planning_document_type": order_type,
                    "planning_document": order,
                    "currency": doc.currency,
                    "amount_currency": part,
                    "amount": base_amount(doc, part),
                    "movement": "expense",
                }
            )
    return result


def invoice_rows(doc) -> list[dict]:
    """An expense by the invoice of the row on its settlement amount."""
    if doc.get("operation_kind") != CUSTOMER_PAYMENT:
        return []
    result = []
    for row in doc.get("payment_details") or []:
        if not row.get("invoice"):
            continue
        invoice_type = row.get("invoice_type") or "Sales Invoice for Payment"
        currency = frappe.db.get_value(invoice_type, row.invoice, "currency") or doc.currency
        result.append(
            {
                "organization": doc.organization,
                "invoice": row.invoice,
                "counterparty": doc.get("counterparty"),
                "currency": currency,
                "amount": round(float(row.get("settlement_amount") or 0), 2),
                "direction": "expense",
            }
        )
    return result


def make_movements(doc) -> dict:
    return {
        "Cash Balance": cash_balance_rows(doc),
        "Payment Calendar": payment_calendar_rows(doc),
        "Invoices for Payment Register": invoice_rows(doc),
    }
