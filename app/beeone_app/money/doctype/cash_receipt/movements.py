# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""GRO-109, GRO-110, GRO-111: movements of the Cash Receipt by «Cash Balance», «Payment Calendar», «Invoices for
Payment Register», the settlements with customers and suppliers (А3), the settlements with advance holders, «Income
Expense» and «Income Expense Cash Basis».

The rows with zero resources are dropped by the platform (FND-006).
"""

import frappe

from beeone_app.money import operation_kinds

CUSTOMER_PAYMENT = "customer_payment"
FAR_DATE = "9999-12-31"
ADVANCE_HOLDER_RETURN = "advance_holder_return"
OTHER = "other"
REVENUE_ITEM = "sales_revenue"


def _kind(doc):
    """The kind the movements are decided by: the base kind of an extra kind of a client application."""
    return operation_kinds.base_kind("Cash Receipt", doc.get("operation_kind"))


def base_amount(doc, amount) -> float:
    """round(amount × exchange_rate / exchange_multiplicity, 2): the amount in the accounting currency."""
    from beeone_app.money.amounts import base_amount

    return base_amount(amount, doc.get("exchange_rate"), doc.get("exchange_multiplicity"))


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
    from beeone_app.company.settings import get_setting

    if doc.get("operation_kind") != CUSTOMER_PAYMENT:
        return []
    from beeone_app.money import calendar

    # T-2779 (А6): the rows without an order close the plans of the invoices and the shipments, FIFO by date
    extra = calendar.settlement_plan_rows(
        doc, "receipt", doc.get("payment_details"), lambda amount: base_amount(doc, amount),
        ("Sales Invoice for Payment", "Sales Shipment"),
    )
    if not get_setting("plan_payment_in_orders"):
        return extra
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
                    "amount_currency": -part,
                    "amount": -base_amount(doc, part),
                    "movement": "expense",
                }
            )
    return result + extra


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
                "amount": -round(float(row.get("settlement_amount") or 0), 2),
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
    from frappe.beeone.registers import posting

    conditions = ["organization = %(organization)s", "contract = %(contract)s", "settlement_type = %(type)s"]
    values = {"organization": doc.organization, "contract": row.contract, "type": settlement_type}
    if by_documents:
        if not row.get("settlement_document"):
            return 0.0
        conditions.append("settlement_document = %(document)s")
        values["document"] = row.settlement_document
    # T-2823: the balance at the moment of the document — a back-dated payment does not clear a later debt
    moment = posting.document_moment(doc)
    conditions.append(
        "(posting_date < %(date)s or (posting_date = %(date)s and coalesce(posting_time, '00:00:00') <= %(time)s))"
    )
    values.update(date=moment.date, time=moment.time)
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
    its balance, the rest is our debt (a receipt). «За документами»: the row of the first type is split by the balance of
    its settlement document (T-2823: an overpayment is an advance, not a debt below zero); a row of the other type is
    not split."""
    from beeone_app.money.amounts import split_debt_advance

    settlement = round(float(row.get("settlement_amount") or 0), 2)
    customer = doc.operation_kind == CUSTOMER_PAYMENT
    first, second = ("debt", "advance") if customer else ("advance", "debt")
    if by_documents and ((row.get("settlement_type") or "debt") != first or not row.get("settlement_document")):
        return [(row.get("settlement_type") or "debt", settlement)]
    balance = settlement_balance(doc, register, row, first, by_documents)
    parts = split_debt_advance(settlement, balance)
    names = {"debt": first, "advance": second}
    return [(names[kind], round(float(amount), 2)) for kind, amount in parts]


def settlement_rows(doc) -> list[dict]:
    """«Розрахунки з покупцями / постачальниками»: one or two register rows per row of the details. The amount in the
    accounting currency is split in proportion, the rounding rest goes to the last part."""
    from beeone_app.money.amounts import share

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
                amount = share(total_base, part, settlement)
            left_base = round(left_base - amount, 2)
            # customer: the advance is a receipt; supplier: the advance is an expense, the debt a receipt (1С)
            receipt = settlement_type == ("advance" if customer else "debt")
            sign = 1 if receipt else -1
            # the overpayment of a settlement document opens its own position: this document (T-2823)
            overflow = by_documents and settlement_type != (row.get("settlement_type") or "debt")
            if overflow:
                document_type, document = "Cash Receipt", doc.get("name")
            elif by_documents and settlement_type == "debt":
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


def open_advance_documents(doc) -> list[dict]:
    """Issue documents of the advance holder with a positive balance in the document currency, the oldest first;
    the rows of this document are left out (re-posting)."""
    return frappe.db.sql(
        """select settlement_document_type, settlement_document, sum(amount_currency) as balance,
            min(posting_date) as issued_on, min(posting_time) as issued_at
        from `tabAdvance Holder Settlements`
        where organization = %(organization)s and employee = %(holder)s and currency = %(currency)s
            and not (registrar_type = 'Cash Receipt' and registrar = %(own)s)
        group by settlement_document_type, settlement_document
        having sum(amount_currency) > 0
        order by issued_on, issued_at, settlement_document""",
        {
            "organization": doc.organization,
            "holder": doc.get("advance_holder"),
            "currency": doc.currency,
            "own": doc.get("name") or "",
        },
        as_dict=True,
    )


def advance_holder_rows(doc) -> list[dict]:
    """The return clears the oldest issue documents with a balance first, the amount is split between them; what no
    open document covers (or all of it, when there is none) is written against this document. An expense is negative."""
    if doc.get("operation_kind") != ADVANCE_HOLDER_RETURN:
        return []
    amount = round(float(doc.get("document_amount") or 0), 2)
    total_base = base_amount(doc, amount)
    parts = []
    left = amount
    for issue in open_advance_documents(doc):
        if left <= 0:
            break
        part = round(min(left, float(issue.balance)), 2)
        parts.append((issue.settlement_document_type, issue.settlement_document, part))
        left = round(left - part, 2)
    if left > 0:
        parts.append(("Cash Receipt", doc.get("name"), left))
    rows = []
    left_base = total_base
    for index, (document_type, document, part) in enumerate(parts):
        base = left_base if index == len(parts) - 1 else round(total_base * part / amount, 2)
        left_base = round(left_base - base, 2)
        rows.append(
            {
                "organization": doc.organization,
                "employee": doc.get("advance_holder"),
                "currency": doc.currency,
                "settlement_document_type": document_type,
                "settlement_document": document,
                "amount_currency": -part,
                "amount": -base,
                "direction": "expense",
            }
        )
    return rows


def income_expense_rows(doc) -> list[dict]:
    """«Інше»: an income by the item and the business line of the header, in the accounting currency."""
    if _kind(doc) != OTHER:
        return []
    return [
        {
            "organization": doc.organization,
            "business_line": doc.get("business_line"),
            "income_expense_item": doc.get("income_expense_item"),
            "income": base_amount(doc, doc.get("document_amount")),
            "direction": "receipt",
        }
    ]


def cash_basis_enabled(doc) -> bool:
    """The option «Доходи і витрати касовим методом» and the cash method in the accounting policy on the date."""
    from beeone_app.company.policy import policy_on_date
    from beeone_app.company.settings import is_enabled

    if not is_enabled("use_cash_basis_reporting"):
        return False
    policy = policy_on_date(doc.organization, doc.get("posting_date"))
    return bool(policy and policy.get("cash_basis_income_expense"))


def cash_basis_rows(doc) -> list[dict]:
    """The income of the cash method: «Інше» by the item of the document; «Оплата від покупця» per row of the details,
    the payment without VAT, the item «Виручка від реалізації», the settlement document of the row."""
    kind = _kind(doc)
    if kind not in (OTHER, CUSTOMER_PAYMENT) or not cash_basis_enabled(doc):
        return []
    base = {
        "organization": doc.organization,
        "business_line": doc.get("business_line"),
        "payment_document_type": "Cash Receipt",
        "payment_document": doc.get("name"),
        "direction": "receipt",
    }
    if kind == OTHER:
        return [
            {
                **base,
                "income_expense_item": doc.get("income_expense_item"),
                "income": base_amount(doc, doc.get("document_amount")),
            }
        ]
    item = frappe.db.get_value("Income Expense Item", {"predefined_id": REVENUE_ITEM})
    rows = []
    for row in doc.get("payment_details") or []:
        net = round(float(row.get("payment_amount") or 0) - float(row.get("vat_amount") or 0), 2)
        if net <= 0:
            continue
        rows.append(
            {
                **base,
                "income_expense_item": item,
                "settlement_document_type": row.get("settlement_document_type"),
                "settlement_document": row.get("settlement_document"),
                "income": base_amount(doc, net),
            }
        )
    return rows


def tax_book_rows(doc) -> list[dict]:
    """«Книга обліку доходів і витрат» (docs/звітність/регістр-книга-обліку.md): the same rule as the Bank Receipt.
    «Оплата від покупця» is «Дохід» (a non-payer's income is all the money received, ПКУ п. 292.1; a payer's is net of VAT),
    the contribution of the owner (item `owner_contribution` of the kind «Інше») is «Не дохід»; the rest is not written."""
    from beeone_app.retail import tax_adapter

    kind = _kind(doc)
    if kind not in (CUSTOMER_PAYMENT, OTHER) or tax_adapter.book_kind(doc.organization, doc.posting_date) is None:
        return []
    item = None
    vat = 0.0
    amount = float(doc.get("document_amount") or 0)
    if kind == CUSTOMER_PAYMENT:
        entry_kind = "income"
        item = frappe.db.get_value("Income Expense Item", {"predefined_id": REVENUE_ITEM})
        from beeone_app.money.doctype.cash_payment.cash_payment_form import is_vat_payer

        if is_vat_payer(doc.organization, doc.posting_date):
            vat = sum(float(row.get("vat_amount") or 0) for row in doc.get("payment_details") or [])
            amount -= vat
    else:
        if frappe.db.get_value("Income Expense Item", doc.get("income_expense_item"), "predefined_id") != "owner_contribution":
            return []
        entry_kind = "non_income"
    return [
        {
            "organization": doc.organization,
            "entry_kind": entry_kind,
            "source_document_type": "Cash Receipt",
            "source_document": doc.get("name"),
            "counterparty": doc.get("counterparty"),
            "item": item or doc.get("income_expense_item"),
            "amount": base_amount(doc, amount),
            "vat_amount": base_amount(doc, vat),
            "entry_date": doc.posting_date,
            "is_manual": 0,
            "direction": "receipt",
        }
    ]


def make_movements(doc) -> dict:
    return {
        "Customer Settlements": settlement_rows(doc) if doc.get("operation_kind") == CUSTOMER_PAYMENT else [],
        "Supplier Settlements": settlement_rows(doc) if doc.get("operation_kind") != CUSTOMER_PAYMENT else [],
        "Cash Balance": cash_balance_rows(doc),
        "Payment Calendar": payment_calendar_rows(doc),
        "Invoices for Payment Register": invoice_rows(doc),
        "Advance Holder Settlements": advance_holder_rows(doc),
        "Income Expense": income_expense_rows(doc),
        "Income Expense Cash Basis": cash_basis_rows(doc),
        "Tax Book Entry": tax_book_rows(doc),
    }
