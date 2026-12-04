# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of Provision Accrual: РЕЗ-1…РЕЗ-5 (BUH-228).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › бухоблік»),
docs/бухоблік/нарахування-резервів.md (Рухи по регістрах). The document has no management entries.

- РЕЗ-1 (doubtful debts) `delta_к` > 0: Дт 944 (К) Кт 38 (К); РЕЗ-2 `delta_к` < 0: Дт 38 (К) Кт 719 (СДВ = `reserve_release_item`).
  `delta_к` = Σ `amount` of the counterparty − its credit balance of 38 without this document (А1).
- РЕЗ-3 (vacations), a row: Дт `expense_account` (СДВ = item of the row; П) Кт 471 on `amount`.
- РЕЗ-4 (warranty), a row: Дт 93 (СДВ = `warranty_expense_item`) Кт 473 (НГ = `item_category`) on `amount`.
- РЕЗ-5 (warranty) storno of a group > 0 (А3): Дт 473 (НГ) Кт 719 (СДВ = `reserve_release_item`).
"""

from decimal import Decimal

from beeone_app.ledger import provisions
from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c

DOCTYPE = "Provision Accrual"
TABLE = "table:rows"
DOUBTFUL, VACATION, WARRANTY = "doubtful_debts", "vacation", "warranty"
EXPENSE_ACCOUNT = "944"
RESERVE_DOUBTFUL = provisions.RESERVE_ACCOUNT
RESERVE_VACATION = provisions.VACATION_RESERVE_ACCOUNT
RESERVE_WARRANTY = provisions.WARRANTY_RESERVE_ACCOUNT
WARRANTY_EXPENSE_ACCOUNT = "93"
INCOME_ACCOUNT = "719"


def _exclude(doc):
    return (DOCTYPE, doc.name) if doc.get("name") else None


def _settings_value(doc, field):
    settings = provisions.settings_of(doc.organization)
    return settings.get(field) if settings else None


def _entry(dr, dr_subconto, cr, cr_subconto, amount, content) -> dict:
    return {"dr": dr, "dr_subconto": dr_subconto, "cr": cr, "cr_subconto": cr_subconto, "amount": amount, "content": content}


def _deltas(doc) -> dict:
    """{counterparty: Decimal delta_к}, the zero ones left out."""
    rows = [{"counterparty": r.get("counterparty"), "amount": r.get("amount")} for r in doc.get("rows") or []]
    result = provisions.delta_by_counterparty(doc.organization, doc.posting_date, rows, _exclude(doc))
    return {key: Decimal(str(value)) for key, value in result.items() if value}


@rule("РЕЗ-1", DOCTYPE, when=lambda ctx: c.kind(ctx.doc) == DOUBTFUL)
def rule_rez_1(ctx: PostingContext) -> list[dict]:
    return [
        _entry(
            EXPENSE_ACCOUNT, c.lenient(EXPENSE_ACCOUNT, counterparty=counterparty),
            RESERVE_DOUBTFUL, c.lenient(RESERVE_DOUBTFUL, counterparty=counterparty),
            delta, "Нараховано резерв сумнівних боргів",
        )
        for counterparty, delta in _deltas(ctx.doc).items()
        if delta > 0
    ]


@rule("РЕЗ-2", DOCTYPE, when=lambda ctx: c.kind(ctx.doc) == DOUBTFUL)
def rule_rez_2(ctx: PostingContext) -> list[dict]:
    item = _settings_value(ctx.doc, "reserve_release_item")
    return [
        _entry(
            RESERVE_DOUBTFUL, c.lenient(RESERVE_DOUBTFUL, counterparty=counterparty),
            INCOME_ACCOUNT, c.lenient(INCOME_ACCOUNT, income_expense_item=item),
            -delta, "Зменшено резерв сумнівних боргів",
        )
        for counterparty, delta in _deltas(ctx.doc).items()
        if delta < 0
    ]


@rule("РЕЗ-3", DOCTYPE, source=TABLE, when=lambda ctx: c.kind(ctx.doc) == VACATION and c.d(c.field(ctx.row, "amount")) > 0)
def rule_rez_3(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    account = c.field(row, "expense_account")
    return [
        _entry(
            account,
            c.lenient(account, income_expense_item=c.field(row, "income_expense_item"), department=c.field(row, "department")),
            RESERVE_VACATION, c.lenient(RESERVE_VACATION),
            c.d(c.field(row, "amount")), "Відрахування в резерв відпусток",
        )
    ]


@rule("РЕЗ-4", DOCTYPE, source=TABLE, when=lambda ctx: c.kind(ctx.doc) == WARRANTY and c.d(c.field(ctx.row, "amount")) > 0)
def rule_rez_4(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    item = _settings_value(ctx.doc, "warranty_expense_item")
    return [
        _entry(
            WARRANTY_EXPENSE_ACCOUNT, c.lenient(WARRANTY_EXPENSE_ACCOUNT, income_expense_item=item),
            RESERVE_WARRANTY, c.lenient(RESERVE_WARRANTY, item_category=c.field(row, "item_category")),
            c.d(c.field(row, "amount")), "Забезпечення гарантійних зобов'язань",
        )
    ]


@rule("РЕЗ-5", DOCTYPE, when=lambda ctx: c.kind(ctx.doc) == WARRANTY)
def rule_rez_5(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    item = _settings_value(doc, "reserve_release_item")
    storno = provisions.warranty_storno(doc.organization, doc.posting_date, _exclude(doc))
    return [
        _entry(
            RESERVE_WARRANTY, c.lenient(RESERVE_WARRANTY, item_category=category),
            INCOME_ACCOUNT, c.lenient(INCOME_ACCOUNT, income_expense_item=item),
            Decimal(str(amount)), "Сторно забезпечення з минулим гарантійним строком",
        )
        for category, amount in sorted(storno.items())
        if amount > 0
    ]
