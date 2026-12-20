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
For a contract in a foreign currency the accounting-currency `amount` of a transfer / advance row is the book value of
the debt by its key (the balance of the register at the average rate of the balance, П(С)БО 21 п. 8, T-3023), not the
currency amount taken as hryvnias; the difference between the sides of an entry is the exchange difference (ВЗЛ-1/2).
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


def _book_amount(doc, register, counterparty, contract, document_type, document, settlement_type, settlement_amount):
    """The book value in the accounting currency of `settlement_amount` of a debt of a foreign-currency contract by its
    key, else None (the amount of the contract currency is the accounting one). Without a balance — A1 on the date."""
    from beeone_app.settlements.doctype.debt_offset import debt_offset_amounts as amounts

    if not contract or not amounts.is_foreign_contract(contract):
        return None
    key = {"organization": doc.organization, "counterparty": _contract_party(contract, counterparty), "contract": contract,
        "settlement_type": settlement_type}
    if document:
        key.update(settlement_document_type=document_type, settlement_document=document)
    value = amounts.book_value(register, key, settlement_amount, amounts.moment_of(doc), doc)
    if value is None:
        currency = frappe.db.get_value("Counterparty Contract", contract, "settlement_currency")
        value = amounts.a1_amount(settlement_amount, currency, amounts.moment_of(doc).date())
    return value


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
        # the debt moves at its book value: the receipt «куди» has the amount of the expense «звідки»
        book = _book_amount(doc, register, row.from_counterparty, row.from_contract, row.get("from_document_type"),
            row.get("from_document"), row.settlement_type, row.settlement_amount)
        out.append(_row(doc, register, doc.organization, row.from_counterparty, row.from_contract, row.get("from_document_type"),
            row.get("from_document"), None, row.settlement_type, row.settlement_amount, book, "expense"))
        to_currency = row.settlement_amount
        if book is not None and not _is_foreign(row.to_contract):
            to_currency = book  # a debt moved to a contract in the accounting currency is kept in it
        out.append(_row(doc, register, doc.organization, row.to_counterparty, row.to_contract, row.get("to_document_type"),
            row.get("to_document"), None, row.settlement_type, to_currency, book, "receipt"))
    return out


def _is_foreign(contract):
    from beeone_app.settlements.doctype.debt_offset.debt_offset_amounts import is_foreign_contract

    return is_foreign_contract(contract)


def _advance_rows(doc, register):
    ledger = "customer" if register == CUSTOMER else "supplier"
    out = []
    for row in doc.get("advance_rows") or []:
        if row.ledger_kind != ledger or not row.get("settlement_amount"):
            continue
        for kind, prefix in (("advance", "advance"), ("debt", "debt")):
            doc_type, document = row.get(f"{prefix}_document_type"), row.get(f"{prefix}_document")
            book = _book_amount(doc, register, doc.counterparty, row.contract, doc_type, document, kind, row.settlement_amount)
            out.append(_row(doc, register, doc.organization, doc.counterparty, row.contract, doc_type, document, None, kind,
                row.settlement_amount, book, "expense"))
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
