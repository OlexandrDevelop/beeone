# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Register movements of Supplier Order, Landed Cost and Cash Transfer.

Sources of truth (sections «Рухи по регістрах»): docs/закупівлі/замовлення-постачальнику.md,
docs/закупівлі/додаткові-витрати.md, docs/гроші/переміщення-коштів.md. The payment calendar of the supplier order and
the management/accounting entries are written by their own subsystems (extenders), not here.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

MONEY = Decimal("0.01")


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value: Decimal) -> float:
    return float(value.quantize(MONEY, rounding=ROUND_HALF_UP))


def _factor(doc) -> Decimal:
    return (_dec(doc.get("exchange_rate")) or Decimal(1)) / (_dec(doc.get("exchange_multiplicity")) or Decimal(1))


def _declare(doctype, registers):
    """Declare the registers the document writes (idempotent; only the registers that exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(doctype)
    wanted = current + [r for r in registers if r not in current and frappe.db.exists("Register", r)]
    if wanted != current:
        from hivefirm.hooks import ensure_document_movements

        ensure_document_movements(doctype, wanted)


# ---------------------------------------------------------------- Supplier Order

SUPPLIER_ORDER_REGISTERS = ["Supplier Orders Register"]


def supplier_order_movements(doc):
    """Receipt of the ordered quantity per row (not for the state group «Скасоване»)."""
    state = doc.get("order_state")
    if state and frappe.db.get_value("Supplier Order State", state, "state_group") == "canceled":
        return {"Supplier Orders Register": []}
    rows = []
    for no, row in enumerate(doc.get("inventory") or [], start=1):
        qty = _dec(row.get("qty")) * _dec(row.get("conversion_factor") or 1)
        if not row.get("item") or qty <= 0:
            continue
        rows.append({"organization": doc.get("organization"), "supplier_order": doc.name, "item": row.item,
            "item_variant": row.get("item_variant") or None, "customer_order": row.get("row_customer_order") or None,
            "qty": float(qty), "expected_date": row.get("row_receipt_date") or doc.get("receipt_date"),
            "direction": "receipt", "line_no": no})
    return {"Supplier Orders Register": rows}


# ---------------------------------------------------------------- Landed Cost

LANDED_COST_REGISTERS = ["Stock", "Purchases Register", "Supplier Settlements", "VAT First Event"]


def landed_cost_movements(doc):
    factor = _factor(doc)
    stock, purchases = [], []
    for no, row in enumerate(doc.get("allocation") or [], start=1):
        amount = _dec(row.get("allocated_amount"))
        if not amount or not row.get("receipt"):
            continue
        receipt = frappe.db.get_value("Purchase Receipt", row.receipt, ["warehouse", "counterparty", "contract"], as_dict=True)
        if not receipt:
            continue
        base = {"organization": doc.get("organization"), "item": row.item, "item_variant": row.get("item_variant") or None,
            "batch": row.get("batch") or None, "line_no": no}
        stock.append({**base, "warehouse": receipt.warehouse, "customer_order": None, "qty": 0,
            "amount": _money(amount * factor), "direction": "receipt"})
        purchases.append({**base, "purchase_document_type": "Purchase Receipt", "purchase_document": row.receipt,
            "counterparty": receipt.counterparty, "contract": receipt.contract, "warehouse": receipt.warehouse,
            "currency": doc.get("currency"), "qty": 0, "amount": 0, "vat_amount": 0, "amount_currency": 0,
            "landed_cost": _money(amount * factor), "direction": "receipt"})
    total = sum((_dec(r.get("total")) for r in doc.get("costs") or []), Decimal(0))
    settlements = []
    if total > 0 and doc.get("contract"):
        settlements.append({"organization": doc.get("organization"), "counterparty": doc.get("counterparty"),
            "contract": doc.get("contract"), "settlement_document_type": None, "settlement_document": None,
            "supplier_order": None, "settlement_type": "debt", "amount_currency": _money(total),
            "amount": _money(total * factor), "direction": "receipt"})
    first_event = []
    vat = sum((_dec(r.get("vat_amount")) for r in doc.get("costs") or []), Decimal(0))
    if vat and doc.get("vat_taxation") == "taxable" and frappe.db.get_value("Counterparty", doc.get("counterparty"), "itn"):
        from hivefirm.company.policy import is_vat_payer
        from hivefirm.company.settings import is_enabled

        if is_enabled("use_vat_accounting") and is_vat_payer(doc.get("organization"), doc.get("posting_date")):
            base_amount = sum((_dec(r.get("total")) - _dec(r.get("vat_amount")) for r in doc.get("costs") or []), Decimal(0))
            first_event.append({"organization": doc.get("organization"), "direction": "received",
                "counterparty": doc.get("counterparty"), "contract": doc.get("contract"),
                "event_document_type": doc.doctype, "event_document": doc.name,
                "vat_rate": (doc.get("costs") or [{}])[0].get("vat_rate"), "event_kind": "service_document",
                "base": _money(base_amount * factor), "vat_amount": _money(vat * factor),
                "event_date": doc.get("posting_date"), "movement": "receipt"})
    return {"Stock": stock, "Purchases Register": purchases, "Supplier Settlements": settlements,
        "VAT First Event": first_event}


# ---------------------------------------------------------------- Cash Transfer

CASH_TRANSFER_REGISTERS = ["Cash Balance"]


def _currency_factor(currency, date) -> Decimal:
    if not currency or currency == frappe.db.get_single_value("HiveFirm Settings", "accounting_currency"):
        return Decimal(1)
    from hivefirm.sales.doctype.customer_order import pricing

    rate, multiplicity = pricing._currency_rate(currency, date)
    return _dec(rate) / (_dec(multiplicity) or Decimal(1))


def cash_transfer_movements(doc):
    """Expense of the source and receipt of the target (the money registers write an expense as a positive amount with
    the direction «expense», as the other money documents)."""
    rows = []
    for side, direction in (("source", "expense"), ("target", "receipt")):
        kind = doc.get(f"{side}_kind")
        account_type = "Cash Box" if kind == "cash" else "Bank Account"
        account = doc.get(f"{side}_cash_box") if kind == "cash" else doc.get(f"{side}_bank_account")
        currency = doc.get(f"{side}_currency")
        amount = _dec(doc.get(f"{side}_amount"))
        if not account or not amount:
            continue
        rows.append({"organization": doc.get("organization"), "cash_kind": kind, "cash_account_type": account_type,
            "cash_account": account, "currency": currency, "amount_currency": _money(amount),
            "amount": _money(amount * _currency_factor(currency, doc.get("posting_date"))),
            "cash_flow_item": doc.get("cash_flow_item"), "direction": direction})
    return {"Cash Balance": rows}


def ensure_movement_registers():
    _declare("Supplier Order", SUPPLIER_ORDER_REGISTERS)
    _declare("Landed Cost", LANDED_COST_REGISTERS)
    _declare("Cash Transfer", CASH_TRANSFER_REGISTERS)
