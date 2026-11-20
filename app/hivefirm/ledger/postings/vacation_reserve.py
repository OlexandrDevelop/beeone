# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of the vacation reserve in payroll: РЕЗ-6…РЕЗ-8 (BUH-264).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › зарплата»),
docs/зарплата/нарахування-зарплати.md, docs/зарплата/інвентаризація-резерву-відпусток.md.

- РЕЗ-6 Payroll Accrual: if the organization creates the vacation reserve, the accrual rows of the kind «Відпустка» and the
  contribution rows of the same kind are written off against 471 within its credit balance (the balance without this document;
  the accrual rows first, then the contributions, in the order of the rows): Дт 471 Кт 661 (Пр) / Кт 651 (ПЗ = `ssc`).
  ЗП-1 / ЗП-5 post only what exceeds the balance (`reserve_cover` is subtracted from their amount).
- РЕЗ-7 Vacation Reserve Inventory, `delta` > 0: Дт expense (СДВ = `vacation_expense_item` of the settings) Кт 471.
- РЕЗ-8 `delta` < 0: Дт 471 Кт 719 (СДВ = `reserve_release_item`) on |`delta`|.
"""

from decimal import Decimal

import frappe

from hivefirm.ledger import provisions
from hivefirm.ledger.postings import PostingContext, rule
from hivefirm.ledger.postings import common as c
from hivefirm.ledger.resolver import account_for

ACCRUAL = "Payroll Accrual"
INVENTORY = "Vacation Reserve Inventory"
VACATION_KIND = "vacation_pay"
RESERVE_ACCOUNT = provisions.VACATION_RESERVE_ACCOUNT
INCOME_ACCOUNT = "719"
ACCRUALS, CONTRIBUTIONS = "accruals", "contributions"


def _creates_reserve(doc) -> bool:
    settings = provisions.settings_of(doc.organization)
    return bool(settings and settings.get("vacation_reserve"))


def _vacation_rows(doc, table: str) -> list:
    return [r for r in doc.get(table) or [] if c.field(r, "earning_kind") == VACATION_KIND and c.d(c.field(r, "amount")) > 0]


def _allocation(doc) -> dict:
    """{(table, idx of the row): the part of the row covered by 471}."""
    if not _creates_reserve(doc):
        return {}
    exclude = (ACCRUAL, doc.name) if doc.get("name") else None
    left = max(Decimal(str(provisions.reserve_credit_balance(doc.organization, RESERVE_ACCOUNT, doc.posting_date, exclude))), Decimal(0))
    result = {}
    for table in (ACCRUALS, CONTRIBUTIONS):
        for row in _vacation_rows(doc, table):
            part = min(c.d(c.field(row, "amount")), left)
            if part > 0:
                result[(table, c.field(row, "idx"))] = part
                left -= part
    return result


def reserve_cover(ctx: PostingContext) -> Decimal:
    """The part of the accrual / contribution row of the context that РЕЗ-6 writes off against 471 (zero for the other rows)."""
    row = ctx.row
    if row is None or c.field(row, "earning_kind") != VACATION_KIND:
        return Decimal(0)
    table = ctx.source.partition(":")[2]
    return _allocation(ctx.doc).get((table, c.field(row, "idx")), Decimal(0))


@rule("РЕЗ-6", ACCRUAL, when=lambda ctx: bool(_allocation(ctx.doc)))
def rule_rez_6(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    tax = frappe.db.get_value("Tax Kind", {"code": "ssc"})
    entries = []
    for (table, idx), amount in _allocation(doc).items():
        row = next(r for r in doc.get(table) if c.field(r, "idx") == idx)
        if table == ACCRUALS:
            cr, cr_subconto = "661", c.lenient("661", employee=c.field(row, "employee"))
        else:
            cr, cr_subconto = "651", c.lenient("651", tax_kind=tax)
        entries.append(
            {
                "dr": RESERVE_ACCOUNT,
                "dr_subconto": c.lenient(RESERVE_ACCOUNT),
                "cr": cr,
                "cr_subconto": cr_subconto,
                "amount": amount,
                "content": "Відпускні за рахунок резерву",
            }
        )
    return entries


def _delta(doc) -> Decimal:
    return provisions.money(c.d(doc.get("delta")))


@rule("РЕЗ-7", INVENTORY, when=lambda ctx: _delta(ctx.doc) > 0)
def rule_rez_7(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    settings = provisions.settings_of(doc.organization)
    item = settings.get("vacation_expense_item") if settings else None
    account = account_for("income_expense", doc.organization, obj=item).account
    return [
        {
            "dr": account,
            "dr_subconto": c.lenient(account, income_expense_item=item),
            "cr": RESERVE_ACCOUNT,
            "cr_subconto": c.lenient(RESERVE_ACCOUNT),
            "amount": _delta(doc),
            "content": "Донараховано резерв відпусток",
        }
    ]


@rule("РЕЗ-8", INVENTORY, when=lambda ctx: _delta(ctx.doc) < 0)
def rule_rez_8(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    settings = provisions.settings_of(doc.organization)
    item = settings.get("reserve_release_item") if settings else None
    return [
        {
            "dr": RESERVE_ACCOUNT,
            "dr_subconto": c.lenient(RESERVE_ACCOUNT),
            "cr": INCOME_ACCOUNT,
            "cr_subconto": c.lenient(INCOME_ACCOUNT, income_expense_item=item),
            "amount": -_delta(doc),
            "content": "Сторно надлишку резерву відпусток",
        }
    ]
