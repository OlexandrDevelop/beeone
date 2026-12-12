# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of the subsystem «склад»: ПЗ-1, ПЗ-2, ОЗ-1, СЗ-1…СЗ-3 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › склад»).
Ордерні документи and the inventory count write no entries (the table «Документи без проводок»).

- Stock Transfer: ПЗ-1 between warehouses / to retail — Дт stock of the receiving warehouse Кт stock of the sender; ПЗ-2 to a
  department — Дт expense (or 23 without an expense item) Кт stock. The cost is the expense of the register «Запаси» (А6).
- Stock Surplus: ОЗ-1 Дт stock Кт 719 (СДВ = `income_item`), amount of the row.
- Stock Write-off: СЗ-1 shortage Дт 947; СЗ-2 spoilage / to expenses Дт expense of the item; СЗ-3 compensation by the culprit.
- Compensating VAT liability (T-2821, ПКУ ст. 198.5): a write-off (СЗ-4) or a transfer to a department (ПЗ-3) marked
  «Нараховувати компенсуюче ПЗ» (`compensating_vat`) of a VAT payer: Дт 949 Кт 643 on the cost of the movement × the rate
  (the rate of the document, else of the item). The liability waits on 643 for the tax invoice «на себе».
"""

import frappe

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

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
    account = c.expense_account(doc, item_name)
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
    return c.stock_credit(ctx, "947", c.lenient("947", income_expense_item=item), "Нестача запасів", batches=True)


@rule("СЗ-2", WRITE_OFF, source="register:Stock", when=_write_off(("spoilage", "to_expenses")))
def rule_sz_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    item = doc.get("expense_item")
    account = c.expense_account(doc, item)
    subconto = c.lenient(account, income_expense_item=item, department=doc.get("department"))
    return c.stock_credit(ctx, account, subconto, "Списання запасів на витрати", batches=True)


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


# ---------------------------------------------------------------- compensating VAT liability (T-2821)


def _compensating(ctx: PostingContext) -> list[dict]:
    from beeone_app.ledger.postings import vat

    doc, row = ctx.doc, ctx.row
    item = c.field(row, "item")
    cost = abs(c.d(c.field(row, "amount")))
    rate = vat.rate_of(doc, item=item)
    amount = vat.vat_of(cost, rate)
    reason = "own_nonproduction" if c.kind(doc) == "to_department" else "non_business_use"
    line = vat._line(cost, rate, item=item, qty=abs(c.d(c.field(row, "qty"))), reason=reason)
    return vat.liability_on_expenses(
        doc, amount, "Компенсуюче податкове зобов'язання (ст. 198.5 ПКУ)", department=doc.get("department"), line=line
    )


def _when_compensating(kinds):
    def when(ctx: PostingContext) -> bool:
        from beeone_app.ledger.postings.vat import compensating_applies

        return c.kind(ctx.doc) in kinds and c.is_stock_expense(ctx.row) and compensating_applies(ctx.doc)

    return when


@rule("СЗ-4", WRITE_OFF, source="register:Stock", when=_when_compensating(("shortage", "spoilage", "to_expenses")))
def rule_sz_4(ctx: PostingContext) -> list[dict]:
    return _compensating(ctx)


@rule("ПЗ-3", TRANSFER, source="register:Stock", when=_when_compensating(("to_department",)))
def rule_pz_3(ctx: PostingContext) -> list[dict]:
    return _compensating(ctx)
