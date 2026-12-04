# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of returnable packaging: ТР-1…ТР-4 (BUH-260).

Source of truth: docs/бухоблік/проводки-документів.md («взаєморозрахунки, закупівлі, продажі (зворотна тара)»).

- ТР-1: Purchase Receipt «Від постачальника», ТЧ «Тара»: Дт РО(запаси, Н, С) Кт РО(розрахунки, Д) (ДР = ця накладна), quantity in the debit.
- ТР-2: Sales Shipment «Продаж», ТЧ «Тара»: Дт РО(розрахунки, Д) (ДР = ця накладна) Кт РО(запаси, Н, С), quantity in the credit.
- ТР-3: Packaging Return «Постачальнику»: Дт РО(розрахунки, Д) Кт РО(запаси), quantity in the credit.
- ТР-4: Packaging Return «Від покупця»: Дт РО(запаси) Кт РО(розрахунки, Д), quantity in the debit.

The amount is the deposit amount of the row; VAT is not charged on the deposit (no 641 / 643 / 644 entries).
"""

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

RECEIPT = "Purchase Receipt"
SHIPMENT = "Sales Shipment"
PACKAGING_RETURN = "Packaging Return"


def _entry(ctx: PostingContext, side: str, content: str) -> list[dict]:
    """The packaging row entry: stock on ``side`` ("dr" / "cr"), settlements on the other side."""
    doc, row = ctx.doc, ctx.row
    item, amount = c.field(row, "item"), c.d(c.field(row, "amount"))
    if not item or amount <= 0:
        return []
    warehouse = doc.get("warehouse")
    stock = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    account, subconto, currency = c.settlements(doc, doc.get("contract"), doc.get("counterparty"))
    other = "cr" if side == "dr" else "dr"
    entry = {
        side: stock,
        f"{side}_subconto": build(stock, item=item, warehouse=warehouse),
        other: account,
        f"{other}_subconto": subconto,
        "amount": c.base(doc, amount),
        f"qty_{side}": float(c.d(c.field(row, "quantity"))),
        "content": content,
    }
    return [c.add_currency(entry, other, currency, amount)]


def _when_receipt(ctx: PostingContext) -> bool:
    return c.kind(ctx.doc) in (None, "", "from_supplier") and bool(ctx.row)


def _when_shipment(ctx: PostingContext) -> bool:
    return (c.kind(ctx.doc) or "sale") == "sale" and bool(ctx.row)


@rule("ТР-1", RECEIPT, source="table:packaging", when=_when_receipt)
def rule_tr_1(ctx: PostingContext) -> list[dict]:
    return _entry(ctx, "dr", "Отримано зворотну тару")


@rule("ТР-2", SHIPMENT, source="table:packaging", when=_when_shipment)
def rule_tr_2(ctx: PostingContext) -> list[dict]:
    return _entry(ctx, "cr", "Передано зворотну тару покупцю")


@rule("ТР-3", PACKAGING_RETURN, source="table:packaging", when=lambda ctx: c.kind(ctx.doc) == "to_supplier" and bool(ctx.row))
def rule_tr_3(ctx: PostingContext) -> list[dict]:
    return _entry(ctx, "cr", "Повернено тару постачальнику")


@rule("ТР-4", PACKAGING_RETURN, source="table:packaging", when=lambda ctx: c.kind(ctx.doc) == "from_customer" and bool(ctx.row))
def rule_tr_4(ctx: PostingContext) -> list[dict]:
    return _entry(ctx, "dr", "Покупець повернув тару")
