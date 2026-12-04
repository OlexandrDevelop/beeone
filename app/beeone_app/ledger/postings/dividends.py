# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of Dividend Accrual: ДИВ-1…ДИВ-3 (BUH-234).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › бухоблік»),
docs/бухоблік/нарахування-дивідендів.md (Рухи по регістрах).
The management entry УП-ДВ-1 is written by the document itself (`make_movements`).

- ДИВ-1 Дт 443 Кт 671 (К = учасник) on `amount` of the row.
- ДИВ-2 withholding of PIT: Дт 671 (К) Кт 641 (ПЗ = PIT) on `pit` > 0.
- ДИВ-3 withholding of the military levy: Дт 671 (К) Кт 642 (ПЗ = military levy) on `military_levy` > 0.
"""

import frappe

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c

DOCTYPE = "Dividend Accrual"
TABLE = "table:founders"
DIVIDENDS, FOUNDERS, PIT_ACCOUNT, LEVY_ACCOUNT = "443", "671", "641", "642"
PIT, MILITARY_LEVY = "pit", "military_levy"


def tax_kind(code: str):
    return frappe.db.get_value("Tax Kind", {"code": code})


def _entry(ctx: PostingContext, dr: str, dr_subconto: dict, cr: str, cr_subconto: dict, amount, content: str) -> list[dict]:
    return [{"dr": dr, "dr_subconto": dr_subconto, "cr": cr, "cr_subconto": cr_subconto, "amount": amount, "content": content}]


def _founder(row) -> dict:
    return c.lenient(FOUNDERS, counterparty=c.field(row, "founder"))


@rule("ДИВ-1", DOCTYPE, source=TABLE, when=lambda ctx: bool(ctx.row) and c.d(c.field(ctx.row, "amount")) > 0)
def rule_div_1(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    return _entry(ctx, DIVIDENDS, c.lenient(DIVIDENDS), FOUNDERS, _founder(row), c.d(c.field(row, "amount")), "Нараховано дивіденди")


@rule("ДИВ-2", DOCTYPE, source=TABLE, when=lambda ctx: bool(ctx.row) and c.d(c.field(ctx.row, "pit")) > 0)
def rule_div_2(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    return _entry(
        ctx, FOUNDERS, _founder(row), PIT_ACCOUNT, c.lenient(PIT_ACCOUNT, tax_kind=tax_kind(PIT)),
        c.d(c.field(row, "pit")), "Утримано ПДФО з дивідендів",
    )


@rule("ДИВ-3", DOCTYPE, source=TABLE, when=lambda ctx: bool(ctx.row) and c.d(c.field(ctx.row, "military_levy")) > 0)
def rule_div_3(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    return _entry(
        ctx, FOUNDERS, _founder(row), LEVY_ACCOUNT, c.lenient(LEVY_ACCOUNT, tax_kind=tax_kind(MILITARY_LEVY)),
        c.d(c.field(row, "military_levy")), "Утримано військовий збір з дивідендів",
    )
