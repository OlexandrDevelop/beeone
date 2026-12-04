# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of Customs Import Declaration (Митна декларація (імпорт)): МДІ-1, МДІ-2 (BUH-261).

Source of truth: docs/бухоблік/проводки-документів.md («закупівлі»), docs/закупівлі/митна-декларація-імпорт.md.

- МДІ-1: per row of «Товари» Дт РО(запаси, Н, С) (Н; С) Кт РО(розрахунки, Д) (К = митниця; Д = `customs_contract`; ДР = цей документ,
  account 377) on `duty_amount`. The sold part of the duty is moved to the cost of sales (РО(собівартість, Н)) by the cost
  recalculation, as for ДВ-1 (the stock movement of the document has no quantity).
- МДІ-2: `vat_total` > 0: Дт 644 (К = митниця; ДР = цей документ) Кт РО(розрахунки, Д) (К; Д).
"""

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

CUSTOMS = "Customs Import Declaration"


def _settlements_credit(doc, amount, entry: dict, content: str) -> dict:
    # the settlements with the customs are on 377 (docs/закупівлі/митна-декларація-імпорт.md): the payments in advance
    # are its debit, the declaration takes them
    account, subconto, currency = c.settlements(doc, doc.get("customs_contract"), doc.get("customs"), sign="debit")
    entry.update(cr=account, cr_subconto=subconto, amount=c.base(doc, amount), content=content)
    return c.add_currency(entry, "cr", currency, amount)


@rule("МДІ-1", CUSTOMS, source="table:goods", when=lambda ctx: bool(ctx.row))
def rule_mdi_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item, amount = c.field(row, "item"), c.d(c.field(row, "duty_amount"))
    if not item or amount <= 0:
        return []
    warehouse = c.field(row, "warehouse")
    dr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    entry = {"dr": dr, "dr_subconto": build(dr, item=item, warehouse=warehouse)}
    return [_settlements_credit(doc, amount, entry, "Ввізне мито")]


@rule("МДІ-2", CUSTOMS, when=lambda ctx: c.d(ctx.doc.get("vat_total")) > 0)
def rule_mdi_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    vat = c.d(doc.get("vat_total"))
    if vat <= 0:
        return []
    dr = c.VAT_CREDIT
    entry = {
        "dr": dr,
        "dr_subconto": build(dr, counterparty=doc.get("customs"), settlement_document=(doc.doctype, doc.name)),
    }
    return [_settlements_credit(doc, vat, entry, "ПДВ при імпорті")]
