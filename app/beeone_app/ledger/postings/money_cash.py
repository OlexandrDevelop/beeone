# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of the cash documents: ПКО-1…6, ВКО-1…7, ПМК-1 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › гроші»).

- Cash Receipt (ПКО): the movements of the settlement registers (А4) against Дт 301 / 302; the other kinds are one entry of
  the document amount (подотчет 372, bank 333, other receipt — an income item).
- Cash Payment (ВКО): the same against Кт 301 / 302; payroll — the movements of «Розрахунки з персоналом».
- Cash Transfer (ПМК): Дт the account of the receiver Кт the account of the sender, from the movements of «Залишки коштів».
The bank is not a counterparty in the system, so the account 333 keeps only the cash flow item.
"""

from decimal import Decimal

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

RECEIPT = "Cash Receipt"
PAYMENT = "Cash Payment"
TRANSFER = "Cash Transfer"
CUSTOMERS, SUPPLIERS = "Customer Settlements", "Supplier Settlements"
IN_TRANSIT = "333"


def cash_money_side(doc, side: str, base_amount, currency_amount=None) -> dict:
    """Дт / Кт 301 (302 for a foreign currency): the cash box of the document, the cash flow item."""
    account = c.cash_account(doc.get("currency"))
    subconto = c.lenient(account, cash_box=c.cash_box_pair(doc.get("cash_box")), cash_flow_item=doc.get("cash_flow_item"))
    return c.money_side(side, account, subconto, base_amount, doc.get("currency"), currency_amount)


def _cash(doc, side, base_amount, currency_amount):
    return cash_money_side(doc, side, base_amount, currency_amount)


def _header_entry(doc, cash_side: str, other_side: str, other_account: str, other_subconto: dict, content: str, **extra) -> list[dict]:
    """One entry of the document amount: the money account on ``cash_side``, the other account on the other side."""
    amount = c.d(doc.get("document_amount"))
    if amount <= 0:
        return []
    base = c.base(doc, amount)
    entry = cash_money_side(doc, cash_side, base, amount)
    entry.update({other_side: other_account, f"{other_side}_subconto": other_subconto, "content": content})
    entry.update(extra)
    return [entry]


def _transit_currency(doc, side: str) -> dict:
    """The currency of 334 (cash in a foreign currency in transit through the bank) on ``side``; empty for 333."""
    if not c.is_foreign(doc.get("currency")):
        return {}
    return {f"currency_{side}": doc.get("currency"), f"currency_amount_{side}": c.d(doc.get("document_amount"))}


# ---------------------------------------------------------------- Cash Receipt

c.settlement_rule("ПКО-1", RECEIPT, ("customer_payment",), (CUSTOMERS,), ("debt",), _cash, "dr", "Оплата від покупця")
c.settlement_rule("ПКО-2", RECEIPT, ("customer_payment",), (CUSTOMERS,), ("advance",), _cash, "dr", "Аванс від покупця")
c.settlement_rule(
    "ПКО-3", RECEIPT, ("supplier_refund",), (SUPPLIERS,), ("debt", "advance"), _cash, "dr", "Повернення коштів постачальником"
)


@rule("ПКО-4", RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "advance_holder_return")
def rule_pko_4(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return _header_entry(doc, "dr", "cr", "372", c.lenient("372", employee=doc.get("advance_holder")), "Повернення залишку підзвітної особи")


@rule("ПКО-5", RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "from_bank")
def rule_pko_5(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    account = c.transit_account(doc.get("currency"))
    subconto = c.lenient(account, cash_flow_item=doc.get("cash_flow_item"))
    return _header_entry(doc, "dr", "cr", account, subconto, "Отримання готівки з банку", **_transit_currency(doc, "cr"))


@rule("ПКО-6", RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "other")
def rule_pko_6(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    item = doc.get("income_expense_item")
    account = account_for("income_expense", doc.organization, obj=item).account
    subconto = c.lenient(account, income_expense_item=item)
    return _header_entry(doc, "dr", "cr", account, subconto, "Інше надходження готівки")


# ---------------------------------------------------------------- Cash Payment

c.settlement_rule("ВКО-1", PAYMENT, ("supplier_payment",), (SUPPLIERS,), ("debt",), _cash, "cr", "Оплата постачальнику")
c.settlement_rule("ВКО-2", PAYMENT, ("supplier_payment",), (SUPPLIERS,), ("advance",), _cash, "cr", "Аванс постачальнику")
c.settlement_rule(
    "ВКО-3", PAYMENT, ("customer_refund",), (CUSTOMERS,), ("debt", "advance"), _cash, "cr", "Повернення коштів покупцю"
)


@rule("ВКО-4", PAYMENT, when=lambda ctx: c.kind(ctx.doc) == "advance_issue")
def rule_vko_4(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    return _header_entry(doc, "cr", "dr", "372", c.lenient("372", employee=doc.get("advance_holder")), "Видача під звіт")


@rule("ВКО-5", PAYMENT, source="register:Payroll Settlements", when=lambda ctx: c.kind(ctx.doc) == "payroll" and bool(ctx.row))
def rule_vko_5(ctx: PostingContext) -> list[dict]:
    doc, row = ctx.doc, ctx.row
    amount = abs(c.d(c.field(row, "amount")))
    if amount <= 0:
        return []
    entry = cash_money_side(doc, "cr", amount, amount)
    entry.update(
        dr="661",
        dr_subconto=c.lenient("661", employee=c.field(row, "employee")),
        content="Виплата зарплати",
    )
    return [entry]


@rule("ВКО-6", PAYMENT, when=lambda ctx: c.kind(ctx.doc) == "to_bank")
def rule_vko_6(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    account = c.transit_account(doc.get("currency"))
    subconto = c.lenient(account, cash_flow_item=doc.get("cash_flow_item"))
    return _header_entry(doc, "cr", "dr", account, subconto, "Здача готівки в банк", **_transit_currency(doc, "dr"))


@rule("ВКО-7", PAYMENT, when=lambda ctx: c.kind(ctx.doc) == "other")
def rule_vko_7(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    item = doc.get("income_expense_item")
    account = account_for("income_expense", doc.organization, obj=item).account
    subconto = c.lenient(account, income_expense_item=item, department=doc.get("department"))
    return _header_entry(doc, "cr", "dr", account, subconto, "Інша видача готівки")


# ---------------------------------------------------------------- Cash Transfer


def _balance_side(row, side: str) -> dict:
    """The account of a movement of «Залишки коштів»: 301 / 302 (cash box) or 311 / 312 (bank account)."""
    bank = c.field(row, "cash_kind") == "bank"
    currency = c.field(row, "currency")
    account = c.bank_account_code(currency) if bank else c.cash_account(currency)
    owner = c.field(row, "cash_account")
    key = "bank_account" if bank else "cash_box"
    value = owner if bank else c.cash_box_pair(owner)
    subconto = c.lenient(account, **{key: value, "cash_flow_item": c.field(row, "cash_flow_item")})
    out = {side: account, f"{side}_subconto": subconto}
    if c.is_foreign(currency):
        out[f"currency_{side}"] = currency
        out[f"currency_amount_{side}"] = abs(c.d(c.field(row, "amount_currency")))
    return out


@rule("ПМК-1", TRANSFER)
def rule_pmk_1(ctx: PostingContext) -> list[dict]:
    rows = c.register_rows(ctx.doc, "Cash Balance")
    source = next((row for row in rows if row.get("direction") == "expense"), None)
    target = next((row for row in rows if row.get("direction") == "receipt"), None)
    if not source or not target:
        return []
    amount = source["amount"]
    if not amount:
        return []
    entry = {**_balance_side(target, "dr"), **_balance_side(source, "cr")}
    entry.update(amount=amount, content="Переміщення коштів")
    return [entry]
