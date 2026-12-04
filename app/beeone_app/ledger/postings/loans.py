# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of credits and loans: КР-1, КР-2, КР-2б, КР-3 (BUH-220).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › гроші»), docs/гроші/кредити-і-позики.md.

- КР-1: Bank Receipt / loan_received with `loan` (instead of НР-6): Дт 311 / 312 Кт `ledger_account` of the loan
  (К = lender; Д = contract of the loan) on `document_amount`.
- КР-2: Bank Payment / loan_repayment with `loan` (instead of СР-7): Дт `ledger_account` (К; Д) Кт 311 / 312 on
  `document_amount − interest_amount`.
- КР-2б: the same, `interest_amount` > 0: Дт 684 (К; Д) Кт 311 / 312 on `interest_amount`; the interest expense was recognized
  by the accrual, so СР-8 does not post it for a document with `loan` either.
- КР-3: Loan Interest Accrual, per row of «Кредити»: Дт 951 (К = lender) Кт 684 (К; Д) on `amount`.

A document without `loan` is posted by the old rules НР-6 / СР-7 / СР-8.
"""

from decimal import Decimal

import frappe

from beeone_app.ledger.postings import _RULES, PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.money_bank import bank_money_side
from beeone_app.money.doctype.bank_payment import bank_payment as _bank_payment  # noqa: F401  (its rules СР-7, СР-8 are registered on import)

BANK_RECEIPT = "Bank Receipt"
BANK_PAYMENT = "Bank Payment"
ACCRUAL = "Loan Interest Accrual"
INTEREST = "684"
LOAN_INTEREST_EXPENSE = "951"


def _has_loan(ctx: PostingContext) -> bool:
    return bool(ctx.doc.get("loan"))


def _loan(name) -> dict:
    return frappe.db.get_value("Loan", name, ["lender", "contract", "ledger_account", "currency"], as_dict=True) or {}


def _interest(doc) -> Decimal:
    return c.d(doc.get("interest_amount"))


def _exclude_loan(code: str, doctype: str, operation: str) -> None:
    """The old rule of the document does not apply to a document with `loan` (T-2284)."""
    for old in _RULES:
        if (old.code, old.doctype, old.operation) == (code, doctype, operation) and not getattr(old.when, "_without_loan", False):
            previous = old.when

            def when(ctx, previous=previous):
                return not ctx.doc.get("loan") and (previous is None or previous(ctx))

            when._without_loan = True
            old.when = when


def _with_loan_side(entry: dict, doc, loan: dict, side: str, amount: Decimal) -> dict:
    account = loan.get("ledger_account")
    entry.update({side: account, f"{side}_subconto": c.lenient(account, counterparty=loan.get("lender"), contract=loan.get("contract"))})
    if c.is_foreign(doc.get("currency")):
        c.add_currency(entry, side, doc.get("currency"), amount)
    return entry


@rule("КР-1", BANK_RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "loan_received" and _has_loan(ctx))
def rule_kr_1(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = c.d(doc.get("document_amount"))
    loan = _loan(doc.get("loan"))
    if amount <= 0 or not loan.get("ledger_account"):
        return []
    entry = bank_money_side(doc, "dr", c.base(doc, amount), amount)
    entry["content"] = "Отримання кредиту (позики)"
    return [_with_loan_side(entry, doc, loan, "cr", amount)]


@rule("КР-2", BANK_PAYMENT, operation="loan_repayment", when=_has_loan)
def rule_kr_2(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    body = c.d(doc.get("document_amount")) - _interest(doc)
    loan = _loan(doc.get("loan"))
    if body <= 0 or not loan.get("ledger_account"):
        return []
    entry = bank_money_side(doc, "cr", c.base(doc, body), body)
    entry["content"] = "Погашення тіла кредиту"
    return [_with_loan_side(entry, doc, loan, "dr", body)]


@rule("КР-2б", BANK_PAYMENT, operation="loan_repayment", when=lambda ctx: _has_loan(ctx) and _interest(ctx.doc) > 0)
def rule_kr_2b(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    interest = _interest(doc)
    loan = _loan(doc.get("loan"))
    if interest <= 0:
        return []
    entry = bank_money_side(doc, "cr", c.base(doc, interest), interest)
    entry.update(
        dr=INTEREST,
        dr_subconto=c.lenient(INTEREST, counterparty=loan.get("lender"), contract=loan.get("contract")),
        content="Сплата відсотків за кредитом",
    )
    if c.is_foreign(doc.get("currency")):
        c.add_currency(entry, "dr", doc.get("currency"), interest)
    return [entry]


@rule("КР-3", ACCRUAL, source="table:loans", when=lambda ctx: bool(ctx.row) and bool(c.field(ctx.row, "loan")))
def rule_kr_3(ctx: PostingContext) -> list[dict]:
    row = ctx.row
    amount = c.d(c.field(row, "amount"))
    if amount <= 0:
        return []
    loan = _loan(c.field(row, "loan"))
    entry = {
        "dr": LOAN_INTEREST_EXPENSE,
        "dr_subconto": c.lenient(LOAN_INTEREST_EXPENSE, counterparty=loan.get("lender")),
        "cr": INTEREST,
        "cr_subconto": c.lenient(INTEREST, counterparty=loan.get("lender"), contract=loan.get("contract")),
        "amount": amount,
        "content": "Нараховано відсотки за кредитом",
    }
    if c.is_foreign(loan.get("currency")):
        c.add_currency(entry, "cr", loan.get("currency"), c.d(c.field(row, "amount_currency")))
    return [entry]


_exclude_loan("СР-7", BANK_PAYMENT, "loan_repayment")
_exclude_loan("СР-8", BANK_PAYMENT, "loan_repayment")
