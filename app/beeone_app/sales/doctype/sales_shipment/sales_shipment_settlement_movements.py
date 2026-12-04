# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: movements of the registers «Розрахунки з покупцями» and «Доходи і витрати» (PRD-069).

Source of truth: docs/продажі/видаткова-накладна.md (А8; «Рухи по регістрах»: Розрахунки з покупцями, Доходи і витрати),
docs/взаєморозрахунки/регістр-розрахунки-з-покупцями.md and docs/фінанси/регістр-доходи-і-витрати.md. Only the kind
`sale` writes them.

* Settlements: one receipt «Борг» per document for `document_amount` (all stock rows, consigned too, and the assets).
  The amount in the settlement currency of the contract follows А8; the amount in the accounting currency is
  `document_amount × rate`. With `settlement_mode = by_documents` the key is this document and the order of the header;
  with `by_contract` both dimensions are empty and the advances of the contract are offset automatically: an expense
  «Аванс» (the payment document of the advance) for min(advance, debt) and a receipt «Борг» for the rest. Under
  `by_documents` only the debt is written (the offset is the document «Взаємозалік»).
* Income: the turnover «Доходи» = the amount without VAT of every own stock row and every asset row, article
  «Виручка від реалізації»; the expenses (the cost) are written by the closing of the month.

An expense is written with a negative amount, a receipt with a positive one, as in the other registers of the document.
"""

from decimal import Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_shipment.sales_shipment_header2_form import ASSETS
from beeone_app.sales.doctype.sales_shipment.sales_shipment_items_form import TABLE
from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import movements
from beeone_app.sales.doctype.sales_shipment.sales_shipment_sales_movements import (
    accounting_factor,
    amount_without_vat,
    is_sale,
)
from beeone_app.sales.doctype.sales_shipment.sales_shipment_stock_movements import DOCTYPE, _is_own, _money

SETTLEMENTS = "Customer Settlements"
INCOME = "Income Expense"
MOVEMENT_REGISTERS = [SETTLEMENTS, INCOME]
BY_DOCUMENTS = "by_documents"
REVENUE_ITEM = "sales_revenue"
EPSILON = Decimal("0.005")


def ensure_settlement_registers():
    """Declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


# ---------------------------------------------------------------- settlements


def _contract_rate(currency, date) -> Decimal:
    """`rate / multiplicity` of the settlement currency on the date (the accounting currency is 1)."""
    rate, multiplicity = pricing._currency_rate(currency, date)
    return rate / multiplicity


def settlement_amount(doc, contract) -> Decimal:
    """А8: the amount of the document in the settlement currency of the contract."""
    amount = pricing._dec(doc.get("document_amount"))
    currency = contract.settlement_currency if contract else None
    if not currency or currency == doc.get("currency"):
        return amount
    return amount * accounting_factor(doc) / _contract_rate(currency, doc.get("posting_date"))


def _advances(doc):
    """[(document type, document, order, amount in the settlement currency, amount)]: the advances of the contract
    with a positive balance, the oldest first; the rows of this document are not counted."""
    conditions = [
        "`organization` = %(organization)s",
        "`counterparty` = %(counterparty)s",
        "`contract` = %(contract)s",
        "`settlement_type` = 'advance'",
    ]
    values = {
        "organization": doc.get("organization"),
        "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"),
    }
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=DOCTYPE)
    rows = frappe.db.sql(
        "select `settlement_document_type`, `settlement_document`, `customer_order`, "
        "sum(`amount_currency`), sum(`amount`) from `tabCustomer Settlements` "
        f"where {' and '.join(conditions)} "
        "group by `settlement_document_type`, `settlement_document`, `customer_order` "
        "having sum(`amount_currency`) > 0 "
        "order by min(`posting_date`), min(`creation`)",
        values,
    )
    return [
        (kind or None, document or None, order or None, Decimal(str(cur)), Decimal(str(acc or 0)))
        for kind, document, order, cur, acc in rows
    ]


def _settlement_row(doc, contract, key, direction, settlement_type, cur, acc):
    return {
        "organization": doc.get("organization"),
        "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"),
        "settlement_document_type": key[0],
        "settlement_document": key[1],
        "customer_order": key[2],
        "settlement_type": settlement_type,
        "amount_currency": _money(cur if direction == "receipt" else -cur),
        "amount": _money(acc if direction == "receipt" else -acc),
        "direction": direction,
    }


@movements(SETTLEMENTS)
def settlement_movements(doc):
    """Receipt «Борг» for the document; the advances of the contract are offset first under `by_contract`."""
    if not is_sale(doc) or not doc.get("contract"):
        return []
    contract = frappe.db.get_value(
        "Counterparty Contract", doc.contract, ["settlement_currency", "settlement_mode"], as_dict=True
    )
    debt_cur = settlement_amount(doc, contract)
    debt_acc = pricing._dec(doc.get("document_amount")) * accounting_factor(doc)
    if debt_cur <= 0:
        return []
    by_documents = bool(contract) and contract.settlement_mode == BY_DOCUMENTS
    key = (DOCTYPE, doc.name, doc.get("customer_order") or None) if by_documents else (None, None, None)
    rows = []
    left_cur, left_acc = debt_cur, debt_acc
    if not by_documents:
        for kind, document, order, adv_cur, adv_acc in _advances(doc):
            if left_cur <= EPSILON:
                break
            take = min(adv_cur, left_cur)
            take_acc = adv_acc if take == adv_cur else adv_acc * take / adv_cur
            rows.append(_settlement_row(doc, contract, (kind, document, order), "expense", "advance", take, take_acc))
            left_acc = left_acc - debt_acc * take / debt_cur
            left_cur -= take
        if left_cur <= EPSILON:
            return rows
    rows.append(_settlement_row(doc, contract, key, "receipt", "debt", left_cur, left_acc))
    return rows


# ---------------------------------------------------------------- income


def _revenue_item():
    return frappe.db.get_value("Income Expense Item", {"predefined_id": REVENUE_ITEM})


@movements(INCOME)
def income_movements(doc):
    """Turnover «Доходи»: the amount without VAT of every own stock row and every asset row."""
    if not is_sale(doc):
        return []
    factor = accounting_factor(doc)
    item = _revenue_item()
    base = {
        "organization": doc.get("organization"),
        "department": doc.get("department"),
        "business_line": doc.get("business_line"),
        "income_expense_item": item,
        "direction": "receipt",
    }
    rows = []
    for no, row in enumerate(doc.get(TABLE) or [], start=1):
        if not row.get("item") or not _is_own(row):
            continue
        order = row.get("row_order") or None
        rows.append(
            {
                **base,
                "order_type": "Customer Order" if order else None,
                "order": order,
                "income": _money(amount_without_vat(doc, row) * factor),
                "line_no": no,
            }
        )
    for no, row in enumerate(doc.get(ASSETS) or [], start=1):
        if not row.get("asset"):
            continue
        rows.append({**base, "income": _money(amount_without_vat(doc, row) * factor), "line_no": no})
    # «Собівартість реалізації» at posting: the expense of «Запаси» of the own rows (FIFO of the batches as in 1С; user
    # 2026-11-23); the closing of the month writes only the correction
    from beeone_app.sales.doctype.sales_shipment.sales_shipment_stock_movements import line_costs

    cost_item = frappe.db.get_value("Income Expense Item", {"predefined_id": "cost_of_goods"})
    orders = {no: (row.get("row_order") or None) for no, row in enumerate(doc.get(TABLE) or [], start=1)}
    by_line: dict = {}
    for (no, _item, _variant), cost in line_costs(doc).items():
        by_line[no] = by_line.get(no, 0) + cost
    for no, cost in sorted(by_line.items()):
        if not cost:
            continue
        order = orders.get(no)
        rows.append(
            {
                **base,
                "income_expense_item": cost_item,
                "direction": "expense",
                "order_type": "Customer Order" if order else None,
                "order": order,
                "expense": _money(cost),
                "line_no": no,
            }
        )
    return rows
