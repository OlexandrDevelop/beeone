# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of Other Expenses (ІВ-1, ІВ-2) and Expense Report (АЗ-1…АЗ-4) (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («фінанси», «гроші › Авансовий звіт»).
The manual operation of finance and the month closing write no entries (the table «Документи без проводок»).

- Other Expenses: ІВ-1 Дт expense of the row Кт settlements with the supplier (net of VAT for a payer, gross for a non-payer);
  ІВ-2 Дт 644 Кт settlements.
- Expense Report: АЗ-1 purchased stock, АЗ-2 expenses, АЗ-3 payments to suppliers (А4), АЗ-4 VAT — all against Кт 372.
"""

from decimal import Decimal

from hivefirm.ledger.postings import PostingContext, rule
from hivefirm.ledger.postings import common as c
from hivefirm.ledger.postings.subconto import build
from hivefirm.ledger.resolver import account_for

OTHER_EXPENSES = "Other Expenses"
EXPENSE_REPORT = "Expense Report"
ACCOUNTABLE = "372"


def _gross(row) -> Decimal:
    return c.d(c.field(row, "total")) or c.d(c.field(row, "amount")) + c.d(c.field(row, "vat_amount"))


def _amount(doc, row) -> Decimal:
    """Without VAT for a payer, with VAT for a non-payer (А7)."""
    return _gross(row) - c.d(c.field(row, "vat_amount")) if c.payer(doc) else _gross(row)


# ---------------------------------------------------------------- Other Expenses


def _settlements_credit(doc, amount: Decimal, entry: dict, content: str) -> dict:
    account, subconto, currency = c.settlements(doc, doc.contract, doc.counterparty)
    entry.update(cr=account, cr_subconto=subconto, amount=c.base(doc, amount), content=content)
    return c.add_currency(entry, "cr", currency, amount)


@rule("ІВ-1", OTHER_EXPENSES, source="table:expenses", when=lambda ctx: bool(ctx.row))
def rule_iv_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = _amount(doc, row)
    if amount <= 0:
        return []
    item = c.field(row, "income_expense_item")
    department = c.field(row, "department") or doc.get("department")
    dr = account_for("income_expense", doc.organization, obj=item).account
    entry = {"dr": dr, "dr_subconto": c.lenient(dr, income_expense_item=item, department=department)}
    return [_settlements_credit(doc, amount, entry, "Інші витрати")]


@rule("ІВ-2", OTHER_EXPENSES, source="table:expenses", when=lambda ctx: bool(ctx.row) and c.payer(ctx.doc) and c.d(c.field(ctx.row, "vat_amount")) != 0)
def rule_iv_2(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    entry = {
        "dr": c.VAT_CREDIT,
        "dr_subconto": build(c.VAT_CREDIT, counterparty=doc.counterparty, settlement_document=(doc.doctype, doc.name)),
    }
    return [_settlements_credit(doc, c.d(c.field(row, "vat_amount")), entry, "ПДВ з інших витрат")]


# ---------------------------------------------------------------- Expense Report


def _accountable(doc, amount_doc: Decimal, entry: dict, content: str) -> dict:
    """The credit of the accountable person: Кт 372 (Пр), the currency amount of a foreign-currency report."""
    entry.update(
        cr=ACCOUNTABLE,
        cr_subconto=c.lenient(ACCOUNTABLE, employee=doc.get("advance_holder")),
        amount=c.base(doc, amount_doc),
        content=content,
    )
    return c.add_currency(entry, "cr", doc.get("currency") if c.is_foreign(doc.get("currency")) else None, amount_doc)


@rule("АЗ-1", EXPENSE_REPORT, source="table:inventory", when=lambda ctx: bool(ctx.row) and bool(c.field(ctx.row, "item")))
def rule_az_1(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = _amount(doc, row)
    item, warehouse = c.field(row, "item"), doc.get("warehouse")
    if amount <= 0:
        return []
    dr = account_for("stock", doc.organization, obj=item, warehouse=warehouse).account
    entry = {"dr": dr, "dr_subconto": build(dr, item=item, warehouse=warehouse), "qty_dr": float(c.d(c.field(row, "qty")))}
    return [_accountable(doc, amount, entry, "Придбано підзвітною особою")]


@rule("АЗ-2", EXPENSE_REPORT, source="table:expenses", when=lambda ctx: bool(ctx.row))
def rule_az_2(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = _amount(doc, row)
    if amount <= 0:
        return []
    item = c.field(row, "income_expense_item")
    dr = account_for("income_expense", doc.organization, obj=item).account
    entry = {"dr": dr, "dr_subconto": c.lenient(dr, income_expense_item=item, department=doc.get("department"))}
    return [_accountable(doc, amount, entry, "Витрати підзвітної особи")]


@rule("АЗ-3", EXPENSE_REPORT, source="register:Supplier Settlements", when=lambda ctx: bool(ctx.row))
def rule_az_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return c.settlement_entries(
        ctx,
        "Supplier Settlements",
        {"debt": "dr", "advance": "dr"},
        lambda amount: {
            "cr": ACCOUNTABLE,
            "cr_subconto": c.lenient(ACCOUNTABLE, employee=doc.get("advance_holder")),
        },
        "Оплата постачальнику підзвітною особою",
    )


@rule("АЗ-4", EXPENSE_REPORT, when=lambda ctx: c.payer(ctx.doc))
def rule_az_4(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    entries = []
    for table in ("inventory", "expenses"):
        for row in doc.get(table) or []:
            vat = c.d(c.field(row, "vat_amount"))
            if vat == 0:
                continue
            entry = {
                "dr": c.VAT_CREDIT,
                "dr_subconto": build(
                    c.VAT_CREDIT, counterparty=c.field(row, "supplier"), settlement_document=(doc.doctype, doc.name)
                ),
            }
            entries.append(_accountable(doc, vat, entry, "ПДВ за авансовим звітом"))
    return entries
