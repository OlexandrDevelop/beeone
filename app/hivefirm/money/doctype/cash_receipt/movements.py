# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-109, GRO-110: movements of the Cash Receipt by «Cash Balance», «Payment Calendar», «Invoices for Payment
Register» and the settlements with customers and suppliers (А3).

The rows with zero resources are dropped by the platform (FND-006); the registers of the advance holders and the
income and expenses are GRO-111.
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


SETTLEMENTS = {
    "customer_payment": ("Customer Settlements", "customer_order", "Customer Settlements"),
    "supplier_refund": ("Supplier Settlements", "supplier_order", "Supplier Settlements"),
}


def settlement_balance(doc, register, row, settlement_type, by_documents) -> float:
    """The balance of the type by the contract of the row (by the settlement document of the row under «за
    документами») in the settlement currency, without this document: the balance «before the document»."""
    conditions = ["organization = %(organization)s", "contract = %(contract)s", "settlement_type = %(type)s"]
    values = {"organization": doc.organization, "contract": row.contract, "type": settlement_type}
    if by_documents:
        if not row.get("settlement_document"):
            return 0.0
        conditions.append("settlement_document = %(document)s")
        values["document"] = row.settlement_document
    if doc.get("name"):
        conditions.append("(registrar is null or registrar != %(own)s or registrar_type != 'Cash Receipt')")
        values["own"] = doc.name
    found = frappe.db.sql(
        f"select coalesce(sum(amount_currency), 0) from `tab{register}` where {' and '.join(conditions)}", values
    )
    return float(found[0][0]) if found else 0.0


def settlement_parts(doc, register, row, by_documents) -> list[tuple]:
    """А3: [(settlement_type, settlement amount)] of the row.

    Customer: the debt is cleared up to its balance, the rest is the advance. Supplier: the advance is returned up to
    its balance, the rest clears the debt (negative). «За документами»: the type of the row, no split."""
    from hivefirm.money.amounts import split_debt_advance

    settlement = round(float(row.get("settlement_amount") or 0), 2)
    customer = doc.operation_kind == CUSTOMER_PAYMENT
    if by_documents:
        return [(row.get("settlement_type") or "debt", settlement)]
    first, second = ("debt", "advance") if customer else ("advance", "debt")
    balance = settlement_balance(doc, register, row, first, False)
    parts = split_debt_advance(settlement, balance)
    names = {"debt": first, "advance": second}
    return [(names[kind], round(float(amount), 2)) for kind, amount in parts]


def settlement_rows(doc) -> list[dict]:
    """«Розрахунки з покупцями / постачальниками»: one or two register rows per row of the details. The amount in the
    accounting currency is split in proportion, the rounding rest goes to the last part."""
    kind = doc.get("operation_kind")
    if kind not in SETTLEMENTS:
        return []
    register, order_field, _ = SETTLEMENTS[kind]
    customer = kind == CUSTOMER_PAYMENT
    result = []
    for row in doc.get("payment_details") or []:
        payment = round(float(row.get("payment_amount") or 0), 2)
        settlement = round(float(row.get("settlement_amount") or 0), 2)
        if payment <= 0 or settlement <= 0 or not row.get("contract"):
            continue
        by_documents = frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") == "by_documents"
        parts = settlement_parts(doc, register, row, by_documents)
        total_base = base_amount(doc, payment)
        left_base = total_base
        for index, (settlement_type, part) in enumerate(parts):
            if index == len(parts) - 1:
                amount = left_base
            else:
                amount = round(total_base * part / settlement, 2)
            left_base = round(left_base - amount, 2)
            receipt = customer and settlement_type == "advance"
            sign = 1 if receipt else -1
            if by_documents and settlement_type == "debt":
                document_type, document = row.get("settlement_document_type"), row.get("settlement_document")
            elif by_documents and not customer:
                document_type, document = row.get("settlement_document_type"), row.get("settlement_document")
            elif settlement_type == "advance" and customer:
                document_type, document = "Cash Receipt", doc.get("name")
            else:
                document_type, document = None, None
            result.append(
                {
                    "organization": doc.organization,
                    "counterparty": doc.get("counterparty"),
                    "contract": row.contract,
                    "settlement_document_type": document_type,
                    "settlement_document": document,
                    order_field: row.get("order") or None,
                    "settlement_type": settlement_type,
                    "amount_currency": sign * part,
                    "amount": sign * amount,
                    "direction": "receipt" if receipt else "expense",
                }
            )
    return result


def make_movements(doc) -> dict:
    return {
        "Customer Settlements": settlement_rows(doc) if doc.get("operation_kind") == CUSTOMER_PAYMENT else [],
        "Supplier Settlements": settlement_rows(doc) if doc.get("operation_kind") != CUSTOMER_PAYMENT else [],
        "Cash Balance": cash_balance_rows(doc),
        "Payment Calendar": payment_calendar_rows(doc),
        "Invoices for Payment Register": invoice_rows(doc),
    }
