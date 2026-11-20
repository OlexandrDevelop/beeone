# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules for Toller Report (Звіт давальцю): ДЗ-1…ДЗ-3 (BUH-263).

Source of truth: docs/бухоблік/проводки-документів.md («виробництво (давальницька сировина)»), docs/виробництво/звіт-давальцю.md.

- ДЗ-1: one-sided Кт 022 (Н; К = замовник) per raw-material row (ТЧ «Витрачена сировина»), quantity in the credit.
- ДЗ-2: Дт РО(розрахунки, Д) (К; Д; ДР = цей документ) Кт РО(дохід, `service_item`) (НГ): `processing_fee + vat_amount`.
- ДЗ-3: VAT payer and `vat_amount` > 0: Дт РО(дохід) (НГ) Кт 643 (К; ДР): `vat_amount`.
"""

from decimal import Decimal

from hivefirm.ledger.postings import PostingContext, rule
from hivefirm.ledger.postings import common as c
from hivefirm.ledger.postings.subconto import build
from hivefirm.ledger.resolver import account_for

TOLLER_REPORT = "Toller Report"
OFF_BALANCE_PROCESSING = "022"


def _revenue(doc) -> tuple[str, dict]:
    item = doc.get("service_item")
    account = account_for("revenue", doc.organization, obj=item).account
    return account, c.lenient(account, item_category=c.category(item))


@rule("ДЗ-1", TOLLER_REPORT, source="table:materials_used", when=lambda ctx: bool(ctx.row))
def rule_dz_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    item = c.field(row, "item")
    amount = c.base(doc, c.d(c.field(row, "amount")))
    if not item or amount <= 0:
        return []
    return [
        {
            "cr": OFF_BALANCE_PROCESSING,
            "cr_subconto": build(OFF_BALANCE_PROCESSING, item=item, counterparty=doc.counterparty),
            "amount": amount,
            "qty_cr": float(c.d(c.field(row, "quantity"))),
            "content": "Використано давальницьку сировину",
        }
    ]


@rule("ДЗ-2", TOLLER_REPORT)
def rule_dz_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    total = c.d(doc.get("processing_fee")) + c.d(doc.get("vat_amount"))
    if total <= 0:
        return []
    dr, dr_subconto, currency = c.settlements(doc, doc.contract, doc.counterparty)
    cr, cr_subconto = _revenue(doc)
    entry = {
        "dr": dr,
        "dr_subconto": dr_subconto,
        "cr": cr,
        "cr_subconto": cr_subconto,
        "amount": c.base(doc, total),
        "content": "Дохід від послуг переробки",
    }
    return [c.add_currency(entry, "dr", currency, total)]


def _when_dz_3(ctx: PostingContext) -> bool:
    return c.payer(ctx.doc) and c.d(ctx.doc.get("vat_amount")) > 0


@rule("ДЗ-3", TOLLER_REPORT, when=_when_dz_3)
def rule_dz_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    vat = c.d(doc.get("vat_amount"))
    if vat <= Decimal(0):
        return []
    dr, dr_subconto = _revenue(doc)
    cr = c.VAT_LIABILITY
    return [
        {
            "dr": dr,
            "dr_subconto": dr_subconto,
            "cr": cr,
            "cr_subconto": build(cr, counterparty=doc.counterparty, settlement_document=(doc.doctype, doc.name)),
            "amount": c.base(doc, vat),
            "content": "ПДВ з послуг переробки",
        }
    ]
