# Copyright (c) 2026, BeeOne contributors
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
        from beeone_app.hooks import ensure_document_movements

        ensure_document_movements(doctype, wanted)


# ---------------------------------------------------------------- Supplier Order

SUPPLIER_ORDER_REGISTERS = ["Supplier Orders Register", "Payment Calendar"]


def _order_state_group(doc):
    state = doc.get("order_state")
    return frappe.db.get_value("Supplier Order State", state, "state_group") if state else None


def supplier_order_movements(doc):
    """«Замовлення постачальникам»: receipt of the ordered quantity per row; an order of the state group «Завершене» also
    gets the expense of its unreceived balance; a «Скасоване» order has no movements. «Платіжний календар»: the planned
    payments to the supplier per row of the calendar (not for «Скасоване»)."""
    group = _order_state_group(doc)
    if group == "canceled":
        return {"Supplier Orders Register": [], "Payment Calendar": []}
    income: dict = {}
    rows = []
    for no, row in enumerate(doc.get("inventory") or [], start=1):
        qty = _dec(row.get("qty")) * _dec(row.get("conversion_factor") or 1)
        if not row.get("item") or qty <= 0:
            continue
        customer_order = row.get("row_customer_order") or None
        key = (row.item, row.get("item_variant") or None, customer_order)
        income[key] = income.get(key, Decimal(0)) + qty
        rows.append({"organization": doc.get("organization"), "supplier_order": doc.name, "item": row.item,
            "item_variant": row.get("item_variant") or None, "customer_order": customer_order,
            "qty": float(qty), "expected_date": row.get("row_receipt_date") or doc.get("receipt_date"),
            "direction": "receipt", "line_no": no})
    if group == "completed":
        from beeone_app.purchases.doctype.supplier_order.supplier_order_checks import received

        remaining = dict(income)
        for key, qty in received(doc).items():
            remaining[key] = remaining.get(key, Decimal(0)) - qty
        rows += [{"organization": doc.get("organization"), "supplier_order": doc.name, "item": item,
            "item_variant": variant, "customer_order": customer_order, "qty": -float(qty),
            "expected_date": doc.get("receipt_date"), "direction": "expense"}
            for (item, variant, customer_order), qty in remaining.items() if qty > 0]
    return {"Supplier Orders Register": rows, "Payment Calendar": _order_calendar_movements(doc)}


def _order_calendar_movements(doc):
    """A planned payment to the supplier per row of the payment calendar (the plan of the order: direction «payment»)."""
    if not doc.get("use_payment_calendar"):
        return []
    rows = [row for row in doc.get("payment_calendar") or [] if row.get("payment_date")]
    if not rows:
        return []
    from beeone_app.company.settings import get_setting

    item = get_setting("cash_flow_item_supplier_payments")
    if not item:
        frappe.throw("Не задано статтю виплат постачальникам")
    factor = _factor(doc)
    return [{"payment_date": row.payment_date, "organization": doc.get("organization"), "direction": "payment",
        "cash_flow_item": item, "counterparty": doc.get("counterparty"), "contract": doc.get("contract"),
        "planning_document_type": doc.doctype, "planning_document": doc.name, "currency": doc.get("currency"),
        "amount_currency": _money(_dec(row.get("payment_amount"))),
        "amount": _money(_dec(row.get("payment_amount")) * factor), "movement": "receipt"} for row in rows]


# ---------------------------------------------------------------- Landed Cost

LANDED_COST_REGISTERS = ["Stock", "Purchases Register", "Supplier Settlements", "VAT First Event",
    "Counterparty Item Price"]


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
        from beeone_app.company.policy import is_vat_payer
        from beeone_app.company.settings import is_enabled

        if is_enabled("use_vat_accounting") and is_vat_payer(doc.get("organization"), doc.get("posting_date")):
            base_amount = sum((_dec(r.get("total")) - _dec(r.get("vat_amount")) for r in doc.get("costs") or []), Decimal(0))
            first_event.append({"organization": doc.get("organization"), "direction": "received",
                "counterparty": doc.get("counterparty"), "contract": doc.get("contract"),
                "event_document_type": doc.doctype, "event_document": doc.name,
                "vat_rate": (doc.get("costs") or [{}])[0].get("vat_rate"), "event_kind": "service_document",
                "base": _money(base_amount * factor), "vat_amount": _money(vat * factor),
                "event_date": doc.get("posting_date"), "movement": "receipt"})
    return {"Stock": stock, "Purchases Register": purchases, "Supplier Settlements": settlements,
        "VAT First Event": first_event, "Counterparty Item Price": landed_supplier_prices(doc)}


def landed_supplier_prices(doc):
    """«Ціни номенклатури контрагентів» with the additional costs: for every allocated row of a receipt that registers
    supplier prices, the price of the receipt row + the allocated costs per unit of the row (with the VAT of the costs
    when the price type includes VAT), at the moment of this document — the «last purchase» of the pricing then includes
    delivery etc. (1С: (СуммаТовара + Сумма + НДС) / Количество)."""
    from frappe.utils import get_datetime

    from beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_movements import (
        supplier_price_context,
        supplier_price_row,
    )

    allocated_total = _dec(doc.get("document_amount")) or sum(
        (_dec(r.get("allocated_amount")) for r in doc.get("allocation") or []), Decimal(0))
    if not allocated_total:
        return []
    costs = doc.get("costs") or []
    with_vat = sum((_dec(r.get("total")) for r in costs), Decimal(0)) or allocated_total
    without_vat = sum((_dec(r.get("total")) - _dec(r.get("vat_amount")) for r in costs), Decimal(0)) or allocated_total
    date = str(doc.get("posting_date"))[:10]
    at = get_datetime(f"{date} {doc.get('posting_time') or '00:00:00'}")
    receipts, rows = {}, []
    for row in doc.get("allocation") or []:
        amount, number = _dec(row.get("allocated_amount")), int(row.get("receipt_row") or 0)
        if not amount or not row.get("receipt") or number < 1:
            continue
        if row.receipt not in receipts:
            receipt = frappe.get_doc("Purchase Receipt", row.receipt)
            receipts[row.receipt] = (receipt, supplier_price_context(receipt))
        receipt, context = receipts[row.receipt]
        inventory = receipt.get("inventory") or []
        if not context or number > len(inventory) or not _dec(inventory[number - 1].get("qty")):
            continue
        source = inventory[number - 1]
        _type, type_includes_vat, type_factor = context
        costs_amount = amount * (with_vat if type_includes_vat else without_vat) / allocated_total
        extra = costs_amount * _factor(doc) / type_factor / _dec(source.get("qty"))
        found = supplier_price_row(receipt, source, context, extra)
        if found:
            rows.append({"period": at, **found})
    return rows


# ---------------------------------------------------------------- Cash Transfer

CASH_TRANSFER_REGISTERS = ["Cash Balance", "Management Entry"]


def _currency_factor(currency, date) -> Decimal:
    if not currency or currency == frappe.db.get_single_value("BeeOne Settings", "accounting_currency"):
        return Decimal(1)
    from beeone_app.sales.doctype.customer_order import pricing

    rate, multiplicity = pricing._currency_rate(currency, date)
    return _dec(rate) / (_dec(multiplicity) or Decimal(1))


def cash_transfer_movements(doc):
    """Expense of the source (negative amounts, direction «expense») and receipt of the target."""
    rows = []
    for side, direction in (("source", "expense"), ("target", "receipt")):
        kind = doc.get(f"{side}_kind")
        account_type = "Cash Box" if kind == "cash" else "Bank Account"
        account = doc.get(f"{side}_cash_box") if kind == "cash" else doc.get(f"{side}_bank_account")
        currency = doc.get(f"{side}_currency")
        amount = _dec(doc.get(f"{side}_amount"))
        if not account or not amount:
            continue
        sign = -1 if direction == "expense" else 1
        rows.append({"organization": doc.get("organization"), "cash_kind": kind, "cash_account_type": account_type,
            "cash_account": account, "currency": currency, "amount_currency": _money(sign * amount),
            "amount": _money(sign * amount * _currency_factor(currency, doc.get("posting_date"))),
            "cash_flow_item": doc.get("cash_flow_item"), "direction": direction})
    return {"Cash Balance": rows}


def ensure_movement_registers():
    _declare("Supplier Order", SUPPLIER_ORDER_REGISTERS)
    _declare("Landed Cost", LANDED_COST_REGISTERS)
    _declare("Cash Transfer", CASH_TRANSFER_REGISTERS)
