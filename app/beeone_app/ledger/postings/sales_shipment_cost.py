# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules for Sales Shipment: cost of sales, commission, processing, fixed assets — ВН-4…ВН-8 (BUH-212).

Source of truth:
- docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › продажі (ВН)», А6)
- tasks/бухоблік/BUH-212-sales-shipment-cost.md
- docs/продажі/видаткова-накладна.md

Rules (`operation_kind` of the document; the rules are selected by it, not by the engine operation):
- ВН-4: `sale`, item type «Запас»: Дт РО(собівартість, Н) (НГ) Кт РО(запаси, Н, С) (Н; С); the cost of the expense movement
  of the register «Запаси» (А6), quantity Кт. Content: «Собівартість реалізації».
- ВН-5: `commission_transfer`: Дт РО(запаси на комісії, Н) (Н; К = комісіонер) Кт РО(запаси, Н, С) (Н; С); the cost,
  quantity Дт and Кт. No debt entries. Content: «Передача товарів комісіонеру».
- ВН-6: `processing_transfer`: Дт 206 (Н; С = склад переробника) Кт РО(запаси, Н, С) (Н; С); the cost, quantity Дт and Кт.
  Content: «Передача сировини в переробку».
- ВН-7: `sale`, row of the table «Майно»: Дт РО(розрахунки, Д) (К; Д; ДР = ця накладна) Кт 712 (НГ empty); `total` of the
  row. Content: «Дохід від продажу необоротного активу».
- ВН-8: `sale`, row of the table «Майно», VAT payer, `vat_amount` ≠ 0: Дт 712 Кт 643 (К; ДР = ця накладна); `vat_amount`
  of the row. Content: «ПДВ з продажу необоротного активу».

A zero cost gives the entry of ВН-4…ВН-6 and ВН-4Б with the quantity alone (T-2822: the quantity of the stock account
follows the register «Запаси»). The register movements carry only own rows, so the rows of the consignor goods
(ВН-К1) never get a cost entry. The final cost is carried over by the step К1 of the period closing.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.company.settings import get_setting
from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings.amounts import to_base
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.postings.vat_flags import is_vat_payer
from beeone_app.ledger.resolver import account_for

DOCTYPE = "Sales Shipment"
SALE = "sale"
COMMISSION_TRANSFER = "commission_transfer"
PROCESSING_TRANSFER = "processing_transfer"
STOCK_ITEM = "stock"
PROCESSING_ACCOUNT = "206"
FIXED_ASSET_INCOME = "712"
VAT_LIABILITY = "643"
CENT = Decimal("0.01")


def _d(val) -> Decimal:
    return Decimal(str(val or 0))


def _field(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    if hasattr(obj, "get"):
        return obj.get(name)
    return getattr(obj, name, None)


def _kind(doc) -> str:
    return doc.get("operation_kind") or SALE


def _accounting_currency() -> str:
    return get_setting("accounting_currency") or "UAH"


def _foreign_currency(contract: str | None) -> str | None:
    """Settlement currency of the contract when it is not the accounting currency."""
    if not contract:
        return None
    currency = frappe.db.get_value("Counterparty Contract", contract, "settlement_currency")
    return currency if currency and currency != _accounting_currency() else None


def _item_values(item: str | None) -> dict:
    if not item:
        return {}
    return frappe.db.get_value("Item", item, ["item_type", "category"], as_dict=True) or {}


def _to_base(doc, value) -> Decimal:
    return to_base(value, doc.currency, doc.exchange_rate, doc.exchange_multiplicity, _accounting_currency())


def _is_stock_expense(row) -> bool:
    """An expense movement of a stock item (the register keeps an expense with a negative quantity)."""
    if not row or not _field(row, "item") or _d(_field(row, "qty")) >= 0:
        return False
    return _item_values(_field(row, "item")).get("item_type") == STOCK_ITEM


def _when_kind(kind: str):
    def when(ctx: PostingContext) -> bool:
        return _kind(ctx.doc) == kind and _is_stock_expense(ctx.row)

    return when


def _cost_entry(ctx: PostingContext, dr: str, dr_subconto: dict, content: str, *, both_quantities: bool):
    """Common part of ВН-4…ВН-6: the cost and the quantity of the movement, the credit side — the stock account."""
    doc, row = ctx.doc, ctx.row
    item, warehouse = _field(row, "item"), _field(row, "warehouse") or doc.get("warehouse")
    cost = abs(_d(_field(row, "amount"))).quantize(CENT, rounding=ROUND_HALF_UP)
    qty = abs(_d(_field(row, "qty")))
    if cost == 0 and qty == 0:
        return []

    account_cr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    entry = {
        "dr": dr,
        "dr_subconto": dr_subconto,
        "cr": account_cr,
        "cr_subconto": build(account_cr, item=item, warehouse=warehouse),
        "amount": cost,
        "qty_cr": float(qty),
        "content": content,
    }
    if both_quantities:
        entry["qty_dr"] = float(qty)
    return [entry]


# ---------------------------------------------------------------- ВН-4: cost of sales


def ledger_cost_on_posting(doc) -> bool:
    """Облікова політика «Собівартість у бухобліку — партіями при проведенні» (T-2719) на дату документа."""
    from beeone_app.company.policy import last_values

    values = last_values(doc.get("organization"), doc.get("posting_date"))
    return bool(values and values.get("ledger_cost_on_posting"))


def _when_vn_4(ctx: PostingContext) -> bool:
    return _when_kind(SALE)(ctx) and not ledger_cost_on_posting(ctx.doc) and not packaging_expense(ctx.doc, ctx.row)


def packaging_expense(doc, movement) -> bool:
    """T-3021: the expense movement of the register «Запаси» written for a row of the table «Тара» (PRD-191). Its credit
    of 281/204 is posted by ТР-2 (at the deposit price), so ВН-4 / ВН-9 / ВН-10 (cost of goods) must not take it.
    The movement is matched with the packaging row by (line_no, item, quantity) — the line_no of both is the row number."""
    from beeone_app.sales.doctype.sales_shipment.sales_shipment import _packaging_rows

    key = (int(_field(movement, "line_no") or 0), _field(movement, "item"), float(abs(_d(_field(movement, "qty")))))
    return any(key == (no, row.get("item"), float(_d(row.get("quantity")))) for no, row in _packaging_rows(doc))


@rule("ВН-4", DOCTYPE, source="register:Stock", when=_when_vn_4)
def rule_vn_4(ctx: PostingContext) -> list[dict]:
    doc, item = ctx.doc, _field(ctx.row, "item")
    account_dr = account_for("cost_of_sales", doc.organization, obj=item).account
    subconto_dr = build(account_dr, item_category=_item_values(item).get("category"))
    return _cost_entry(ctx, account_dr, subconto_dr, "Собівартість реалізації", both_quantities=False)


# ---------------------------------------------------------------- ВН-4Б: cost of sales by the ledger batches (as 1C)


def _when_vn_4b(ctx: PostingContext) -> bool:
    row = ctx.row
    if not row or _kind(ctx.doc) != SALE or _field(row, "stock_owner") == "consigned":
        return False
    if _item_values(_field(row, "item")).get("item_type") != STOCK_ITEM or _d(_field(row, "qty")) <= 0:
        return False
    return ledger_cost_on_posting(ctx.doc)


def _stock_qty(row) -> Decimal:
    return _d(_field(row, "qty")) * (_d(_field(row, "conversion_factor")) or Decimal(1))


def _batch_costs(doc, account) -> dict:
    """Собівартість рядків «Запаси» з партій рахунку `account` (рядки по черзі; кеш на документ)."""
    from beeone_app.ledger import stock_batches

    flags = getattr(doc, "flags", None)
    if flags is None:
        flags = frappe._dict()
    cache = flags.get("ledger_batch_costs") or {}
    if account not in cache:
        rows = []
        for row in doc.get("inventory") or []:
            item = _field(row, "item")
            if _field(row, "stock_owner") == "consigned" or _item_values(item).get("item_type") != STOCK_ITEM:
                continue
            if account_for("stock", doc.organization, obj=item, warehouse=doc.get("warehouse")).account != account:
                continue
            rows.append((int(_field(row, "idx") or 0), item, _stock_qty(row)))
        cache[account] = stock_batches.costs(doc, account, rows)
        flags.ledger_batch_costs = cache
    return cache[account]


@rule("ВН-4Б", DOCTYPE, source="table:inventory", when=_when_vn_4b)
def rule_vn_4b(ctx: PostingContext) -> list[dict]:
    """Як 1С УТП: собівартість списує накладна при проведенні за партіями FIFO рахунку запасів (T-2719)."""
    doc, row = ctx.doc, ctx.row
    item, warehouse = _field(row, "item"), doc.get("warehouse")
    account_cr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    cost = _batch_costs(doc, account_cr).get(int(_field(row, "idx") or 0), Decimal(0))
    if cost == 0 and _stock_qty(row) == 0:
        return []
    account_dr = account_for("cost_of_sales", doc.organization, obj=item).account
    return [{
        "dr": account_dr,
        "dr_subconto": build(account_dr, item_category=_item_values(item).get("category")),
        "cr": account_cr,
        "cr_subconto": build(account_cr, item=item, warehouse=warehouse),
        "amount": cost,
        "qty_cr": float(_stock_qty(row)),
        "content": "Собівартість реалізації",
    }]


# ---------------------------------------------------------------- ВН-5: transfer to a commission agent


@rule("ВН-5", DOCTYPE, source="register:Stock", when=_when_kind(COMMISSION_TRANSFER))
def rule_vn_5(ctx: PostingContext) -> list[dict]:
    doc, item = ctx.doc, _field(ctx.row, "item")
    account_dr = account_for("consigned_stock", doc.organization, obj=item).account
    subconto_dr = build(account_dr, item=item, counterparty=doc.counterparty)
    return _cost_entry(ctx, account_dr, subconto_dr, "Передача товарів комісіонеру", both_quantities=True)


# ---------------------------------------------------------------- ВН-6: transfer to processing


@rule("ВН-6", DOCTYPE, source="register:Stock", when=_when_kind(PROCESSING_TRANSFER))
def rule_vn_6(ctx: PostingContext) -> list[dict]:
    doc, item = ctx.doc, _field(ctx.row, "item")
    # the warehouse of the processor is not a field of the document yet: a field of the document or of the row is used
    processor = _field(ctx.row, "processor_warehouse") or doc.get("processor_warehouse")
    subconto_dr = build(PROCESSING_ACCOUNT, item=item, warehouse=processor)
    return _cost_entry(ctx, PROCESSING_ACCOUNT, subconto_dr, "Передача сировини в переробку", both_quantities=True)


# ---------------------------------------------------------------- ВН-7, ВН-8: fixed assets


def _asset_row(ctx: PostingContext) -> bool:
    return bool(ctx.row) and _kind(ctx.doc) == SALE


def _when_vn_8(ctx: PostingContext) -> bool:
    if not _asset_row(ctx):
        return False
    return is_vat_payer(ctx.doc.organization, ctx.doc.posting_date) and _d(_field(ctx.row, "vat_amount")) != 0


@rule("ВН-7", DOCTYPE, source="table:assets", when=_asset_row)
def rule_vn_7(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    total = _d(_field(row, "total"))
    if total <= 0:
        return []

    foreign = _foreign_currency(doc.contract)
    account_dr = account_for("settlements", doc.organization, contract=doc.contract, currency=bool(foreign)).account
    subconto_dr = build(
        account_dr,
        counterparty=doc.counterparty,
        contract=doc.contract,
        settlement_document=(doc.doctype, doc.name),
    )
    entry = {
        "dr": account_dr,
        "dr_subconto": subconto_dr,
        "cr": FIXED_ASSET_INCOME,
        "cr_subconto": build(FIXED_ASSET_INCOME),
        "amount": _to_base(doc, total),
        "content": "Дохід від продажу необоротного активу",
    }
    if foreign:
        entry["currency_dr"] = foreign
        entry["currency_amount_dr"] = total
    return [entry]


@rule("ВН-8", DOCTYPE, source="table:assets", when=_when_vn_8)
def rule_vn_8(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    vat_amount = _d(_field(row, "vat_amount"))
    if vat_amount == 0:
        return []
    return [
        {
            "dr": FIXED_ASSET_INCOME,
            "dr_subconto": build(FIXED_ASSET_INCOME),
            "cr": VAT_LIABILITY,
            "cr_subconto": build(
                VAT_LIABILITY, counterparty=doc.counterparty, settlement_document=(doc.doctype, doc.name)
            ),
            "amount": _to_base(doc, vat_amount),
            "content": "ПДВ з продажу необоротного активу",
        }
    ]
