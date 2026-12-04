# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Service Act: movements of the register «Розрахунки з покупцями» (PRD-095).

Source of truth: docs/продажі/акт-виконаних-робіт.md (А8; «Рухи по регістрах › Розрахунки з покупцями») and
docs/взаєморозрахунки/регістр-розрахунки-з-покупцями.md. One receipt «Борг» per document for `document_amount`:
the amount in the settlement currency of the contract follows А8, the amount in the accounting currency is
`document_amount × exchange_rate / exchange_multiplicity`. With `settlement_mode = by_documents` the key is this
act and the order of the header; with `by_contract` both dimensions are empty and the advance of the contract is
offset automatically by two expenses (the advance and the debt) for min(advance, debt). Under `by_documents`
the advance is offset by the document of mutual settlements (VZR), not here.

An expense is written with a negative amount, a receipt with a positive one, as in the other registers.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.service_act.service_act_registry import movements
from beeone_app.sales.doctype.service_act.service_act_sales_movements import DOCTYPE, accounting_factor

SETTLEMENTS = "Customer Settlements"
BY_DOCUMENTS = "by_documents"
MONEY = Decimal("0.01")
EPSILON = Decimal("0.005")


def ensure_settlement_registers():
    """Declare the registers the document writes (idempotent; the registers must exist)."""
    from beeone_app.sales.doctype.service_act.service_act_income_movements import INCOME

    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    wanted_names = [SETTLEMENTS, INCOME]
    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in wanted_names if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in wanted_names):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def _money(value) -> float:
    return float(Decimal(value).quantize(MONEY, rounding=ROUND_HALF_UP))


def settlement_amount(doc, contract) -> Decimal:
    """А8: the amount of the document in the settlement currency of the contract."""
    amount = pricing._dec(doc.get("document_amount"))
    currency = contract.settlement_currency if contract else None
    if not currency or currency == doc.get("currency"):
        return amount
    rate, multiplicity = pricing._currency_rate(currency, doc.get("posting_date"))
    converted = amount * accounting_factor(doc) / (rate / multiplicity)
    return converted.quantize(MONEY, rounding=ROUND_HALF_UP)


def _own_offset(doc) -> dict:
    """Advance already offset by this document (a posted act that is reposted): positive amounts by key."""
    if not doc.get("name"):
        return {}
    rows = frappe.db.sql(
        "select `settlement_document_type`, `settlement_document`, `customer_order`, "
        "sum(`amount_currency`), sum(`amount`) from `tabCustomer Settlements` "
        "where `registrar` = %s and `registrar_type` = %s and `settlement_type` = 'advance' "
        "group by `settlement_document_type`, `settlement_document`, `customer_order`",
        (doc.name, DOCTYPE),
    )
    return {
        (kind or None, document or None, order or None): (-Decimal(str(cur or 0)), -Decimal(str(acc or 0)))
        for kind, document, order, cur, acc in rows
    }


def _advances(doc):
    """[(key, amount in the settlement currency, amount)] of the advances of the contract with a positive balance."""
    from frappe.beeone.registers.query import current_balance

    filters = {
        "organization": doc.get("organization"),
        "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"),
        "settlement_type": "advance",
    }
    balances: dict = {}
    for row in current_balance(SETTLEMENTS, filters=filters, lock=True, resources=["amount_currency", "amount"]) or []:
        key = (row.get("settlement_document_type") or None, row.get("settlement_document") or None, row.get("customer_order") or None)
        cur, acc = balances.get(key, (Decimal(0), Decimal(0)))
        balances[key] = (cur + Decimal(str(row.get("amount_currency") or 0)), acc + Decimal(str(row.get("amount") or 0)))
    for key, (cur, acc) in _own_offset(doc).items():
        old_cur, old_acc = balances.get(key, (Decimal(0), Decimal(0)))
        balances[key] = (old_cur + cur, old_acc + acc)
    return [(key, cur, acc) for key, (cur, acc) in balances.items() if cur > 0]


def _row(doc, key, direction, settlement_type, cur, acc):
    sign = 1 if direction == "receipt" else -1
    return {
        "organization": doc.get("organization"),
        "counterparty": doc.get("counterparty"),
        "contract": doc.get("contract"),
        "settlement_document_type": key[0],
        "settlement_document": key[1],
        "customer_order": key[2],
        "settlement_type": settlement_type,
        "amount_currency": _money(sign * cur),
        "amount": _money(sign * acc),
        "direction": direction,
    }


@movements(SETTLEMENTS)
def settlement_movements(doc):
    """Receipt «Борг» for the act; under `by_contract` the advance is offset by two expenses."""
    contract = None
    if doc.get("contract"):
        contract = frappe.db.get_value(
            "Counterparty Contract", doc.contract, ["settlement_currency", "settlement_mode"], as_dict=True
        )
    debt_cur = settlement_amount(doc, contract)
    debt_acc = pricing._dec(doc.get("document_amount")) * accounting_factor(doc)
    by_documents = bool(contract) and contract.settlement_mode == BY_DOCUMENTS
    key = (DOCTYPE, doc.name, doc.get("customer_order") or None) if by_documents else (None, None, None)
    rows = [_row(doc, key, "receipt", "debt", debt_cur, debt_acc)]
    if by_documents or not doc.get("contract") or debt_cur <= 0:
        return rows
    left = debt_cur
    for adv_key, adv_cur, adv_acc in _advances(doc):
        if left <= EPSILON:
            break
        take = min(adv_cur, left)
        rows.append(_row(doc, adv_key, "expense", "advance", take, adv_acc if take == adv_cur else adv_acc * take / adv_cur))
        rows.append(_row(doc, key, "expense", "debt", take, debt_acc * take / debt_cur))
        left -= take
    return rows
