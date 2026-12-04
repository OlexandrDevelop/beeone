# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: movements of the register «Запаси, передані/прийняті на комісію» (PRD-068).

Source of truth: docs/продажі/видаткова-накладна.md («Запаси, передані на комісію»; «Продаж запасів, прийнятих на
комісію», П8) and docs/склад/регістр-запаси-на-комісії.md.

* `commission_transfer`: a receipt `transferred` / `on_hand` of the own rows — the commission agent is the `counterparty`
  of the document, the amount is the cost of the row by А7 (the same parts and costs as the register «Запаси»).
* `sale`, rows «Прийняті на комісію»: the internal move `accepted`/`on_hand` → `accepted`/`sold` (an expense and a
  receipt); the dimensions are the consignor (the counterparty of `consignor_contract`) and `consignor_contract`, the
  amount is the current valuation of the accepted stock under the contract.

An expense is written with a negative quantity and amount, a receipt with a positive one, as in the other registers of
the document. Cancelling and editing a posted document are done by the platform from the list returned here; the
control of the balance «accepted, on hand» is in `sales_shipment_balance_checks.py`.
"""

from decimal import Decimal

import frappe

from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import movements
from beeone_app.sales.doctype.sales_shipment.sales_shipment_stock_movements import (
    DOCTYPE,
    _base_qty,
    _is_own,
    _money,
    _parts,
    _stock_rows,
    _unit_cost,
)

COMMISSION = "Consignment Stock"
COMMISSION_TRANSFER = "commission_transfer"


def ensure_commission_register():
    """Declare the register the document writes (idempotent; the register must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    if COMMISSION in current or not frappe.db.exists("Register", COMMISSION):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, current + [COMMISSION])


def _consigned_valuation(doc, filters) -> Decimal:
    """Cost of a base unit of the accepted stock on hand (amount / quantity), without the rows of this document."""
    conditions, values = [], {}
    for key, value in filters.items():
        if value in (None, ""):
            conditions.append(f"(`{key}` IS NULL OR `{key}` = '')")
        else:
            conditions.append(f"`{key}` = %({key})s")
            values[key] = value
    if doc.get("name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=doc.name, own_type=DOCTYPE)
    rows = frappe.db.sql(
        f"select coalesce(sum(`qty`), 0), coalesce(sum(`amount`), 0) from `tabConsignment Stock` where {' and '.join(conditions)}",
        values,
    )
    qty, amount = rows[0] if rows else (0, 0)
    qty, amount = Decimal(str(qty or 0)), Decimal(str(amount or 0))
    return amount / qty if qty > 0 else Decimal(0)


def _transfer_rows(doc):
    """Receipt «передані комісіонеру, у наявності» for every part of the own stock rows."""
    rows = []
    for no, row, batch, qty, fifo in _parts(doc):
        if not _is_own(row):
            continue
        variant = row.get("item_variant") or None
        unit = _unit_cost(doc, fifo, row.item, variant, batch)
        rows.append(
            {
                "organization": doc.get("organization"),
                "kind": "transferred",
                "state": "on_hand",
                "counterparty": doc.get("counterparty"),
                "contract": doc.get("contract"),
                "item": row.item,
                "item_variant": variant,
                "batch": batch,
                "qty": float(qty),
                "amount": _money(qty * unit),
                "direction": "receipt",
                "line_no": no,
            }
        )
    return rows


def _consigned_sale_rows(doc):
    """Expense «accepted, on hand» and receipt «accepted, sold» for every row «Прийняті на комісію»."""
    rows = []
    for no, row in _stock_rows(doc):
        if _is_own(row) or not row.get("consignor_contract"):
            continue
        contract = row.consignor_contract
        variant = row.get("item_variant") or None
        batch = row.get("batch") or None
        qty = _base_qty(row)
        unit = _consigned_valuation(
            doc,
            {
                "organization": doc.get("organization"),
                "kind": "accepted",
                "state": "on_hand",
                "contract": contract,
                "item": row.item,
                "item_variant": variant,
                "batch": batch,
            },
        )
        amount = _money(qty * unit)
        base = {
            "organization": doc.get("organization"),
            "kind": "accepted",
            "counterparty": frappe.db.get_value("Counterparty Contract", contract, "counterparty"),
            "contract": contract,
            "item": row.item,
            "item_variant": variant,
            "batch": batch,
            "line_no": no,
        }
        rows.append({**base, "state": "on_hand", "qty": -float(qty), "amount": -amount, "direction": "expense"})
        rows.append({**base, "state": "sold", "qty": float(qty), "amount": amount, "direction": "receipt"})
    return rows


@movements(COMMISSION)
def commission_movements(doc):
    """Transfer to a commission agent (own rows) or the sale of the stock accepted on commission."""
    kind = doc.get("operation_kind")
    if kind == COMMISSION_TRANSFER:
        return _transfer_rows(doc)
    if kind == "sale":
        return _consigned_sale_rows(doc)
    return []
