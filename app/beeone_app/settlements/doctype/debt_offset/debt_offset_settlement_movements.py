# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Debt Offset: movements of «Розрахунки з покупцями» and «Розрахунки з постачальниками» (T-2259).

Source of truth: docs/взаєморозрахунки/взаємозалік.md («Рухи по регістрах»):
* `counter_claims`, `inter_organization`: an expense of `settlement_amount` for every row of «Борги покупців» /
  «Борги постачальникам» by the key of the row; for `inter_organization` the second organization gets the mirror
  expenses (the rows of the customer debts — in its supplier register, the supplier debts — in its customer register)
  by `mirror_contract` and `second_counterparty`;
* `debt_transfer`: an expense by the key «звідки» and a receipt by the key «куди» for the same amount;
* `advance_offset`: an expense of «Аванс» by `advance_document` and an expense of «Борг» by `debt_document`.
The settlement registers keep the sign: an expense is negative. The counterparty of a key is the counterparty of the
row's contract (a row may settle a related counterparty's contract), else the header counterparty.
"""

import frappe

from beeone_app.settlements.doctype.debt_offset.debt_offset_registry import movements

CUSTOMER = "Customer Settlements"
SUPPLIER = "Supplier Settlements"
MANAGEMENT = "Management Entry"
INCOME = "Income Expense"
REGISTERS = [CUSTOMER, SUPPLIER, INCOME, MANAGEMENT]
ORDER_FIELD = {CUSTOMER: "customer_order", SUPPLIER: "supplier_order"}


def ensure_movement_registers():
    from beeone_app.purchases.purchase_documents_movements import _declare

    _declare("Debt Offset", REGISTERS)


def _contract_party(contract, default):
    return (frappe.db.get_value("Counterparty Contract", contract, "counterparty") if contract else None) or default


def _row(doc, register, organization, counterparty, contract, document_type, document, order, settlement_type,
        amount_currency, amount, direction):
    sign = -1 if direction == "expense" else 1
    return {
        "organization": organization,
        "counterparty": _contract_party(contract, counterparty),
        "contract": contract,
        "settlement_document_type": document_type if document else None,
        "settlement_document": document or None,
        ORDER_FIELD[register]: order or None,
        "settlement_type": settlement_type,
        "amount_currency": sign * abs(float(amount_currency or 0)),
        "amount": sign * abs(float(amount if amount not in (None, 0) else amount_currency or 0)),
        "direction": direction,
    }


def _debt_rows(doc, register):
    table, order_field = ("customer_debts", "customer_order") if register == CUSTOMER else ("supplier_debts", "supplier_order")
    out = []
    for row in doc.get(table) or []:
        if not row.get("settlement_amount"):
            continue
        out.append(_row(doc, register, doc.organization, doc.counterparty, row.contract, row.get("settlement_document_type"),
            row.get("settlement_document"), row.get(order_field), row.settlement_type, row.settlement_amount,
            row.get("amount"), "expense"))
    return out


def _mirror_rows(doc, register):
    """inter_organization: the second organization's register gets the rows of the opposite table of the first."""
    if doc.operation_kind != "inter_organization" or not doc.get("second_organization"):
        return []
    table = "supplier_debts" if register == CUSTOMER else "customer_debts"
    out = []
    for row in doc.get(table) or []:
        if not row.get("settlement_amount") or not row.get("mirror_contract"):
            continue
        out.append(_row(doc, register, doc.second_organization, doc.second_counterparty, row.mirror_contract, None, None,
            None, row.settlement_type, row.settlement_amount, row.get("amount"), "expense"))
    return out


def _transfer_rows(doc, register):
    ledger = "customer" if register == CUSTOMER else "supplier"
    out = []
    for row in doc.get("debt_transfers") or []:
        if row.ledger_kind != ledger or not row.get("settlement_amount"):
            continue
        out.append(_row(doc, register, doc.organization, row.from_counterparty, row.from_contract, row.get("from_document_type"),
            row.get("from_document"), None, row.settlement_type, row.settlement_amount, None, "expense"))
        out.append(_row(doc, register, doc.organization, row.to_counterparty, row.to_contract, row.get("to_document_type"),
            row.get("to_document"), None, row.settlement_type, row.settlement_amount, None, "receipt"))
    return out


def _advance_rows(doc, register):
    ledger = "customer" if register == CUSTOMER else "supplier"
    out = []
    for row in doc.get("advance_rows") or []:
        if row.ledger_kind != ledger or not row.get("settlement_amount"):
            continue
        out.append(_row(doc, register, doc.organization, doc.counterparty, row.contract, row.get("advance_document_type"),
            row.get("advance_document"), None, "advance", row.settlement_amount, None, "expense"))
        out.append(_row(doc, register, doc.organization, doc.counterparty, row.contract, row.get("debt_document_type"),
            row.get("debt_document"), None, "debt", row.settlement_amount, None, "expense"))
    return out


def _rows(doc, register):
    kind = doc.operation_kind
    if kind in ("counter_claims", "inter_organization"):
        return _debt_rows(doc, register) + _mirror_rows(doc, register)
    if kind == "debt_transfer":
        return _transfer_rows(doc, register)
    if kind == "advance_offset":
        return _advance_rows(doc, register)
    return []


@movements(CUSTOMER)
def customer_settlement_movements(doc):
    return _rows(doc, CUSTOMER)


@movements(SUPPLIER)
def supplier_settlement_movements(doc):
    return _rows(doc, SUPPLIER)
