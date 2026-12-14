# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of Asset Impairment: ЗК-1…ЗК-4 (T-2869).

Source of truth: docs/бухоблік/проводки-документів.md («майно»), docs/майно/зменшення-корисності.md (А1, А2); П(С)БО 28 п. 15, 18.

- ЗК-1: loss charged to expenses → Дт 972 Кт 131 / 132 / 133 (the wear account of the group; an asset without one — Кт account of the cost).
- ЗК-2: loss within the surplus of a revalued asset → Дт 411 / 412 Кт 131 / 132 / 133.
- ЗК-3: reversal within the loss earlier charged to expenses → Дт 131 / 132 / 133 Кт 742.
- ЗК-4: reversal of the part earlier charged to the surplus → Дт 131 / 132 / 133 Кт 411 / 412.
"""

from decimal import Decimal

from beeone_app.assets import impairment
from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.assets import asset_accounts

DOCTYPE = impairment.DOCTYPE
ZERO = Decimal(0)


def _values(ctx: PostingContext) -> tuple[str, str, dict]:
    row = ctx.row
    asset = c.field(row, "asset")
    cost, wear = asset_accounts(asset)
    carrying = c.d(c.field(row, "carrying_amount"))
    return asset, wear or cost, impairment.split(ctx.doc, asset, carrying, c.d(c.field(row, "recoverable_amount")))


def _entry(dr: str, cr: str, asset, amount, content: str) -> dict:
    return {
        "dr": dr,
        "dr_subconto": c.lenient(dr, fixed_asset=asset),
        "cr": cr,
        "cr_subconto": c.lenient(cr, fixed_asset=asset),
        "amount": amount,
        "content": content,
    }


def _part(key: str):
    return lambda ctx: bool(ctx.row) and _values(ctx)[2][key] > 0


@rule("ЗК-1", DOCTYPE, source="table:assets", when=_part("loss_expense"))
def rule_zk_1(ctx: PostingContext) -> list[dict]:
    asset, credit, split = _values(ctx)
    return [_entry(impairment.EXPENSE_ACCOUNT, credit, asset, c.base(ctx.doc, split["loss_expense"]),
                   "Втрати від зменшення корисності (П(С)БО 28 п. 15)")]


@rule("ЗК-2", DOCTYPE, source="table:assets", when=_part("loss_surplus"))
def rule_zk_2(ctx: PostingContext) -> list[dict]:
    asset, credit, split = _values(ctx)
    return [_entry(split["account"], credit, asset, c.base(ctx.doc, split["loss_surplus"]),
                   "Зменшення корисності в межах дооцінки (П(С)БО 28 п. 15)")]


@rule("ЗК-3", DOCTYPE, source="table:assets", when=_part("recovery_income"))
def rule_zk_3(ctx: PostingContext) -> list[dict]:
    asset, debit, split = _values(ctx)
    return [_entry(debit, impairment.INCOME_ACCOUNT, asset, c.base(ctx.doc, split["recovery_income"]),
                   "Відновлення корисності (П(С)БО 28 п. 18)")]


@rule("ЗК-4", DOCTYPE, source="table:assets", when=_part("recovery_surplus"))
def rule_zk_4(ctx: PostingContext) -> list[dict]:
    asset, debit, split = _values(ctx)
    return [_entry(debit, split["account"], asset, c.base(ctx.doc, split["recovery_surplus"]),
                   "Відновлення корисності в дооцінку (П(С)БО 28 п. 18)")]
