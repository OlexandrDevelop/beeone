# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Sales Shipment: movements of the registers «ПДВ: перша подія» and «Книга обліку доходів і витрат» (PRD-070).

Source of truth: docs/продажі/видаткова-накладна.md («Рухи по регістрах › ПДВ: перша подія, Бухгалтерський, Книга обліку
доходів і витрат») and docs/пдв/регістр-перша-подія.md. Only the kind `sale` writes them.

* VAT first event: a receipt «issued» / «goods_shipment» per VAT rate (rows with the same rate are collapsed) when VAT
  accounting is on, the document is taxable, the organization is a VAT payer, the VAT is not zero and the buyer has a tax
  number. А1/А5 (docs/пдв/регістр-перша-подія.md, docs/пдв/податкова-накладна.md): the part of the shipment offset against
  the advances of the contract (the rows «Аванс» of «Розрахунки з покупцями» of this document) is covered by the payment —
  the receipt is the uncovered part only, and the not issued balance of the covering payment is written off by an expense
  (beeone_app/vat/first_event_cover.py). The tax liability is written by the tax invoice, not here.
* Tax book: a sole proprietor on the general system gets one expense `cost_of_goods` per stock row (the registrar, the shipment, is the source document) on the date of the
  document; the amount is the cost of the expense of the document in «Запаси» (the estimate, the closing of the month
  refines it). The income is not written: it is recognized by the receipt of money.
* The accounting entries are formed by the subsystem «бухоблік» from the registry of the movements; nothing is written here.
"""

from decimal import Decimal

import frappe

from beeone_app.company.policy import is_vat_payer
from beeone_app.company.settings import is_enabled
from beeone_app.retail import tax_adapter
from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.sales_shipment.sales_shipment_header2_form import ASSETS
from beeone_app.sales.doctype.sales_shipment.sales_shipment_items_form import TABLE
from beeone_app.sales.doctype.sales_shipment.sales_shipment_registry import movements
from beeone_app.sales.doctype.sales_shipment.sales_shipment_sales_movements import (
    accounting_factor,
    amount_without_vat,
    is_sale,
)
from beeone_app.sales.doctype.sales_shipment.sales_shipment_stock_movements import DOCTYPE, _money, stock_movements

FIRST_EVENT = "VAT First Event"
BOOK = "Tax Book Entry"
MOVEMENT_REGISTERS = [FIRST_EVENT, BOOK]
EVENT_KIND = "goods_shipment"  # «Відвантаження»
COST_ITEM = "cost_of_goods"
FOP_GENERAL = "fop_general"
TAXABLE = "taxable"


def ensure_tax_registers():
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


def _written(doc) -> bool:
    if not is_sale(doc) or not is_enabled("use_vat_accounting") or doc.get("vat_taxation") != TAXABLE:
        return False
    if not is_vat_payer(doc.get("organization"), doc.get("posting_date")):
        return False
    return bool(frappe.db.get_value("Counterparty", doc.get("counterparty"), "itn"))


@movements(FIRST_EVENT)
def first_event_movements(doc):
    if not _written(doc):
        return []
    factor = accounting_factor(doc)
    per_rate: dict = {}
    rows = [row for row in doc.get(TABLE) or [] if row.get("item")]
    rows += [row for row in doc.get(ASSETS) or [] if row.get("asset")]
    for row in rows:
        vat = pricing._dec(row.get("vat_amount"))
        if vat == 0:
            continue
        entry = per_rate.setdefault(row.get("vat_rate"), [Decimal(0), Decimal(0)])
        entry[0] += amount_without_vat(doc, row)
        entry[1] += vat
    from beeone_app.sales.doctype.sales_shipment.sales_shipment_settlement_movements import settlement_movements
    from beeone_app.vat.first_event_cover import first_event_rows

    per_rate = {rate: (base * factor, vat * factor) for rate, (base, vat) in per_rate.items()}
    total = pricing._dec(doc.get("document_amount")) * factor
    return first_event_rows(doc, DOCTYPE, EVENT_KIND, per_rate, total, settlement_movements(doc))


@movements(BOOK)
def book_movements(doc):
    """Expense «cost_of_goods» per stock row: the cost of the expense of the document in «Запаси»."""
    if not is_sale(doc) or tax_adapter.book_kind(doc.get("organization"), doc.get("posting_date")) != FOP_GENERAL:
        return []
    cost: dict = {}
    for row in stock_movements(doc):
        cost[row["line_no"]] = cost.get(row["line_no"], Decimal(0)) - Decimal(str(row["amount"]))
    item = frappe.db.get_value("Income Expense Item", {"predefined_id": COST_ITEM})
    return [
        {
            "organization": doc.get("organization"),
            "entry_kind": "expense",
            "counterparty": doc.get("counterparty"),
            "item": item,
            "amount": _money(amount),
            "vat_amount": 0,
            "entry_date": doc.get("posting_date"),
            "direction": "receipt",
            "line_no": no,
        }
        for no, amount in sorted(cost.items())
        if amount > 0
    ]
