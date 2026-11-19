# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of the subsystem «склад»: ПЗ-1, ПЗ-2, ОЗ-1, СЗ-1…СЗ-3 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › склад»).
Ордерні документи and the inventory count write no entries (the table «Документи без проводок»).

- Stock Transfer: ПЗ-1 between warehouses / to retail — Дт stock of the receiving warehouse Кт stock of the sender; ПЗ-2 to a
  department — Дт expense (or 23 without an expense item) Кт stock. The cost is the expense of the register «Запаси» (А6).
- Stock Surplus: ОЗ-1 Дт stock Кт 719 (СДВ = `income_item`), amount of the row.
- Stock Write-off: СЗ-1 shortage Дт 947; СЗ-2 spoilage / to expenses Дт expense of the item; СЗ-3 compensation by the culprit.
"""

import frappe

from hivefirm.ledger.postings import PostingContext, rule
from hivefirm.ledger.postings import common as c
from hivefirm.ledger.postings.subconto import build
from hivefirm.ledger.resolver import account_for

TRANSFER = "Stock Transfer"
SURPLUS = "Stock Surplus"
WRITE_OFF = "Stock Write-off"
PRODUCTION_ACCOUNT = "23"


def _transfer_to_warehouse(ctx: PostingContext) -> bool:
    return c.kind(ctx.doc) in (None, "", "between_warehouses", "to_retail") and c.is_stock_expense(ctx.row)


@rule("ПЗ-1", TRANSFER, source="register:Stock", when=_transfer_to_warehouse)
def rule_pz_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item, receiver = c.field(row, "item"), doc.get("warehouse_to")
    dr = account_for("stock", doc.organization, obj=item, warehouse=receiver).account
    return c.stock_credit(ctx, dr, build(dr, item=item, warehouse=receiver), "Переміщення запасів", both_quantities=True)


def _expense_debit(doc, item_name) -> tuple[str, dict]:
    """РО(доходи і витрати, стаття) (СДВ; П) or the account 23 when the document names no expense item."""
    department = doc.get("department")
    if not item_name:
        return PRODUCTION_ACCOUNT, c.lenient(PRODUCTION_ACCOUNT, department=department)
    account = account_for("income_expense", doc.organization, obj=item_name).account
    return account, c.lenient(account, income_expense_item=item_name, department=department)


@rule("ПЗ-2", TRANSFER, source="register:Stock", when=lambda ctx: c.kind(ctx.doc) == "to_department" and c.is_stock_expense(ctx.row))
def rule_pz_2(ctx: PostingContext) -> list[dict]:
    account, subconto = _expense_debit(ctx.doc, ctx.doc.get("expense_item"))
    return c.stock_credit(ctx, account, subconto, "Передача запасів у підрозділ")


@rule("ОЗ-1", SURPLUS, source="table:inventory", when=lambda ctx: bool(ctx.row))
def rule_oz_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item, warehouse = c.field(row, "item"), doc.get("warehouse")
    amount = c.d(c.field(row, "amount"))
    if not item or amount <= 0:
        return []
    dr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    income = doc.get("income_item") or c.predefined_item("surplus_income")
    return [
        {
            "dr": dr,
            "dr_subconto": build(dr, item=item, warehouse=warehouse),
            "cr": "719",
            "cr_subconto": c.lenient("719", income_expense_item=income),
            "amount": amount,
            "qty_dr": float(c.d(c.field(row, "qty")) * (c.d(c.field(row, "conversion_factor")) or 1)),
            "content": "Оприбуткування надлишків",
        }
    ]


def _write_off(kinds):
    def when(ctx: PostingContext) -> bool:
        return c.kind(ctx.doc) in kinds and c.is_stock_expense(ctx.row)

    return when


@rule("СЗ-1", WRITE_OFF, source="register:Stock", when=_write_off(("shortage",)))
def rule_sz_1(ctx: PostingContext) -> list[dict]:
    item = ctx.doc.get("expense_item") or c.predefined_item("shortage")
    return c.stock_credit(ctx, "947", c.lenient("947", income_expense_item=item), "Нестача запасів")


@rule("СЗ-2", WRITE_OFF, source="register:Stock", when=_write_off(("spoilage", "to_expenses")))
def rule_sz_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    item = doc.get("expense_item")
    account = account_for("income_expense", doc.organization, obj=item).account
    subconto = c.lenient(account, income_expense_item=item, department=doc.get("department"))
    return c.stock_credit(ctx, account, subconto, "Списання запасів на витрати")


def _when_sz_3(ctx: PostingContext) -> bool:
    doc = ctx.doc
    return c.kind(doc) == "shortage" and bool(doc.get("culprit")) and c.d(doc.get("compensation_amount")) > 0


@rule("СЗ-3", WRITE_OFF, when=_when_sz_3)
def rule_sz_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    counterparty = frappe.db.get_value("Individual", doc.culprit, "counterparty")
    return [
        {
            "dr": "375",
            "dr_subconto": build("375", counterparty=counterparty),
            "cr": "716",
            "cr_subconto": build("716", counterparty=counterparty),
            "amount": c.d(doc.compensation_amount),
            "content": "Відшкодування нестачі винною особою",
        }
    ]
