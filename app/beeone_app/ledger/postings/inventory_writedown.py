# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of «Уцінка запасів» (Inventory Writedown): УЦ-1, УЦ-2 (T-2834, НП(С)БО 9 п. 24-28).

Source of truth: docs/склад/уцінка-запасів.md, docs/бухоблік/проводки-документів.md («склад»).

- УЦ-1 (`writedown`): Дт 946 (НГ = категорія номенклатури) Кт рахунку запасів рядка (Н; С; Партія рядка) — сума уцінки,
  без кількості: вартість партії зменшується, кількість та сама (`stock_batches`), наступне списання бере уцінену вартість.
- УЦ-2 (`reversal`): Дт рахунку запасів рядка (Н; С; Партія рядка) Кт 719 (СДВ = `income_item` документа, інакше «Інші
  доходи») — сума відновлення (у межах попередньої уцінки партії, рахує документ), без кількості.

The batch is given by the row, so `postings.batches` keeps it. Tax differences do not arise: since 2015 the object of the
profit tax is the accounting result (ПКУ ст. 134.1.1), the writedown is not among the differences of ст. 138-141.
"""

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c

DOCTYPE = "Inventory Writedown"
WRITEDOWN = "writedown"
REVERSAL = "reversal"
LOSS_ACCOUNT = "946"
INCOME_ACCOUNT = "719"
BATCH = "batch"


def _row(kind):
    def when(ctx: PostingContext) -> bool:
        return c.kind(ctx.doc) == kind and bool(ctx.row) and c.d(c.field(ctx.row, "amount")) > 0

    return when


def stock_subconto(account, row) -> dict:
    """Субконто рахунку запасів рядка: номенклатура, склад і партія рядка."""
    subconto = c.lenient(account, item=c.field(row, "item"), warehouse=c.field(row, "warehouse"))
    if c.field(row, "batch"):
        subconto[BATCH] = (c.field(row, "batch_type"), c.field(row, "batch"))
    return subconto


@rule("УЦ-1", DOCTYPE, source="table:items", when=_row(WRITEDOWN))
def rule_uts_1(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    account = c.field(row, "account")
    category = c.item_values(c.field(row, "item")).get("category")
    return [{
        "dr": LOSS_ACCOUNT,
        "dr_subconto": c.lenient(LOSS_ACCOUNT, item_category=category),
        "cr": account,
        "cr_subconto": stock_subconto(account, row),
        "amount": c.d(c.field(row, "amount")),
        "content": "Уцінка запасів до чистої вартості реалізації",
    }]


@rule("УЦ-2", DOCTYPE, source="table:items", when=_row(REVERSAL))
def rule_uts_2(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    account = c.field(row, "account")
    income = doc.get("income_item") or c.predefined_item("other_income")
    return [{
        "dr": account,
        "dr_subconto": stock_subconto(account, row),
        "cr": INCOME_ACCOUNT,
        "cr_subconto": c.lenient(INCOME_ACCOUNT, income_expense_item=income),
        "amount": c.d(c.field(row, "amount")),
        "content": "Відновлення вартості раніше уцінених запасів",
    }]
