# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Debt Adjustment: totals and movements (T-2259).

Source of truth: docs/взаєморозрахунки/коригування-боргу.md («Підсумки», «Рухи по регістрах»):
* settlements (customer / supplier by `ledger_kind` of the row): the write-offs and «Зменшити борг» — an expense,
  «Збільшити борг» — a receipt; keys: organization, counterparty, contract, settlement document, order, type;
* «Доходи і витрати»: `write_off_receivable` — an expense (also with `reserve_created`: the management plan has no reserve, T-2842), `write_off_payable` — an income,
  `manual` — by the sign of the rows (a decrease of a receivable — expense, an increase — income; a decrease of a
  payable — income, an increase — expense); the amount is |document_amount| (for `manual` the net of the rows).
For a contract in a foreign currency `amount` of a row is the book value of the debt by its key, not the currency amount
or the rate of the date (А2, П(С)БО 21 п. 8, T-3023): КБ-1…4 and «Доходи і витрати» take it from there.
The settlement registers keep the sign (an expense is negative); «Доходи і витрати» writes positive `income`/`expense`.
"""

import frappe

CUSTOMER = "Customer Settlements"
SUPPLIER = "Supplier Settlements"
INCOME = "Income Expense"
MANAGEMENT = "Management Entry"
REGISTERS = [CUSTOMER, SUPPLIER, INCOME, MANAGEMENT]
DEFAULT_ITEMS = {"write_off_receivable": "bad_debt", "write_off_payable": "payable_write_off_income"}


def ensure_movement_registers():
    from beeone_app.purchases.purchase_documents_movements import _declare

    _declare("Debt Adjustment", REGISTERS)


def _decrease(doc, row) -> bool:
    if doc.operation_kind in ("write_off_receivable", "write_off_payable"):
        return True
    return row.get("adjustment_direction") != "increase"


def recalculate(doc):
    """document_amount = Σ amount; for `manual` — Σ increases − Σ decreases."""
    total = 0.0
    for row in doc.get("debts") or []:
        amount = abs(float(row.get("amount") or row.get("settlement_amount") or 0))
        if not row.get("amount"):
            row.amount = amount
        total += -amount if (doc.operation_kind == "manual" and _decrease(doc, row)) else amount
    doc.document_amount = total


def _row_key(doc, row, register):
    from beeone_app.settlements.doctype.debt_offset.debt_offset_amounts import ORDER_FIELDS

    counterparty = frappe.db.get_value("Counterparty Contract", row.contract, "counterparty") or doc.counterparty
    key = {"organization": doc.organization, "counterparty": counterparty, "contract": row.contract, "settlement_type": row.get("settlement_type") or "debt"}
    if row.get("settlement_document"):
        key["settlement_document_type"] = row.get("settlement_document_type")
        key["settlement_document"] = row.get("settlement_document")
    if row.get("order") and row.get("order_type") in ("Customer Order", "Supplier Order"):
        key[ORDER_FIELDS[register]] = row.get("order")
    return key


def apply_book_values(doc):
    """`amount` of the rows of foreign-currency contracts = the book value of the settled part of the debt by the key (А2)."""
    from beeone_app.settlements.doctype.debt_offset import debt_offset_amounts as amounts

    changed = False
    for row in doc.get("debts") or []:
        if not row.get("settlement_amount") or not row.get("contract") or not amounts.is_foreign_contract(row.contract):
            continue
        register = SUPPLIER if row.get("ledger_kind") == "supplier" else CUSTOMER
        if not _decrease(doc, row):
            continue  # an increase has no book value yet: it is made at the rate of the date (`amount` of the row)
        value = amounts.book_value(register, _row_key(doc, row, register), row.settlement_amount, amounts.moment_of(doc), doc)
        if value is not None and abs(float(row.get("amount") or 0) - value) > 0.004:
            row.amount = value
            changed = True
    if changed:
        recalculate(doc)


def check_row_balances(doc):
    """A write-off / decrease does not exceed the balance of the debt by the key of the row (docs «Перевірки»)."""
    from beeone_app.settlements.doctype.debt_offset.debt_offset_posting_checks import check_row_balance

    for no, row in enumerate(doc.get("debts") or [], start=1):
        if not _decrease(doc, row) or not row.get("settlement_amount"):
            continue
        register = SUPPLIER if row.get("ledger_kind") == "supplier" else CUSTOMER
        check_row_balance(doc, register, _row_key(doc, row, register), abs(float(row.settlement_amount)), row.get("idx") or no)


def _settlement_rows(doc, register):
    ledger = "customer" if register == CUSTOMER else "supplier"
    order_field = "customer_order" if register == CUSTOMER else "supplier_order"
    out = []
    for no, row in enumerate(doc.get("debts") or [], start=1):
        if row.ledger_kind != ledger or not row.get("settlement_amount"):
            continue
        direction = "expense" if _decrease(doc, row) else "receipt"
        sign = -1 if direction == "expense" else 1
        counterparty = frappe.db.get_value("Counterparty Contract", row.contract, "counterparty") or doc.counterparty
        out.append({
            "organization": doc.organization, "counterparty": counterparty, "contract": row.contract,
            "settlement_document_type": row.get("settlement_document_type") if row.get("settlement_document") else None,
            "settlement_document": row.get("settlement_document") or None,
            order_field: row.get("order") if row.get("order_type") in ("Customer Order", "Supplier Order") else None,
            "settlement_type": row.settlement_type,
            "amount_currency": sign * abs(float(row.settlement_amount)),
            "amount": sign * abs(float(row.get("amount") or row.settlement_amount)),
            "direction": direction, "line_no": no,
        })
    return out


def _income_rows(doc):
    kind = doc.operation_kind
    if kind == "write_off_receivable":
        net = -sum(abs(float(r.get("amount") or 0)) for r in doc.get("debts") or [])
    elif kind == "write_off_payable":
        net = sum(abs(float(r.get("amount") or 0)) for r in doc.get("debts") or [])
    else:
        net = 0.0
        for row in doc.get("debts") or []:
            amount = abs(float(row.get("amount") or 0))
            receivable = row.ledger_kind == "customer"
            increase = not _decrease(doc, row)
            # receivable: increase → income, decrease → expense; payable: decrease → income, increase → expense
            net += amount if (receivable == increase) else -amount
    # the same item as УП-КБ-1…3 of «Управлінський» (the predefined one when the document has none)
    item = doc.get("income_expense_item") or (
        frappe.db.get_value("Income Expense Item", {"predefined_id": DEFAULT_ITEMS[kind]}) if kind in DEFAULT_ITEMS else None
    )
    if not net or not item:
        return []
    base = {"organization": doc.organization, "department": None, "business_line": doc.get("business_line"),
        "income_expense_item": item}
    if net > 0:
        return [{**base, "income": round(net, 2), "direction": "receipt"}]
    return [{**base, "expense": round(-net, 2), "direction": "expense"}]


def make_movements(doc):
    apply_book_values(doc)
    return {CUSTOMER: _settlement_rows(doc, CUSTOMER), SUPPLIER: _settlement_rows(doc, SUPPLIER), INCOME: _income_rows(doc)}
