# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Posting rules of Bank Receipt and Card Payment: НР-1…НР-8, ПК-1, ПК-2 (T-2267).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › гроші»).
The rules of Bank Payment (СР-1…СР-8) are registered by the document module itself (GRO-169).

- Bank Receipt: НР-1 payment of a customer, НР-2 refund of a supplier (А4 against Дт 311 / 312); НР-3, НР-4 the acquirer
  (credited amount, commission of the acquiring); НР-5 collection; НР-6 loan received (a document with `loan` is posted by КР-1, loans.py); НР-7 sale of currency and НР-8 other
  receipt — kinds the DocType has not got yet, the rules wait for them; НР-9 the reimbursement of the Pension Fund
  for the sick leaves, Дт 311 Кт 377 (К = the counterparty, T-2596).
- Card Payment: ПК-1 payment of a customer to the card terminal (Дт 333), ПК-2 the refund to the card (Кт 333).
"""

from decimal import Decimal

import frappe

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.subconto import build
from beeone_app.ledger.resolver import account_for

BANK_RECEIPT = "Bank Receipt"
CARD_PAYMENT = "Card Payment"
CUSTOMERS, SUPPLIERS = "Customer Settlements", "Supplier Settlements"
IN_TRANSIT = "333"
CURRENCY_IN_TRANSIT = "334"


def bank_money_side(doc, side: str, base_amount, currency_amount=None) -> dict:
    """Дт / Кт 311 (312 for a foreign currency): the bank account of the document, the cash flow item."""
    account = c.bank_account_code(doc.get("currency"))
    subconto = c.lenient(account, bank_account=doc.get("bank_account"), cash_flow_item=doc.get("cash_flow_item"))
    return c.money_side(side, account, subconto, base_amount, doc.get("currency"), currency_amount)


def _acquirer(doc):
    terminal = doc.get("acquiring_terminal")
    return frappe.db.get_value("Acquiring Terminal", terminal, "acquirer") if terminal else None


def card_money_side(doc, side: str, base_amount, currency_amount=None) -> dict:
    """Дт / Кт 333 (К = the acquirer of the terminal; СРГК)."""
    subconto = c.lenient(IN_TRANSIT, counterparty=_acquirer(doc), cash_flow_item=doc.get("cash_flow_item"))
    return c.money_side(side, IN_TRANSIT, subconto, base_amount)


# ---------------------------------------------------------------- Bank Receipt

c.settlement_rule(
    "НР-1", BANK_RECEIPT, ("customer_payment",), (CUSTOMERS,), ("debt", "advance"), bank_money_side, "dr", "Оплата від покупця (банк)"
)
c.settlement_rule(
    "НР-2", BANK_RECEIPT, ("supplier_refund",), (SUPPLIERS,), ("debt", "advance"), bank_money_side, "dr",
    "Повернення коштів постачальником",
)


def _acquiring_sum(doc, name: str, fallback: str) -> Decimal:
    rows = doc.get("acquiring_details") or []
    return sum((c.d(c.field(row, name)) for row in rows), Decimal(0)) or c.d(doc.get(fallback))


@rule("НР-3", BANK_RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "from_acquirer")
def rule_nr_3(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = _acquiring_sum(doc, "credited_amount", "document_amount")
    if amount <= 0:
        return []
    entry = bank_money_side(doc, "dr", c.base(doc, amount), amount)
    entry.update(cr=IN_TRANSIT, cr_subconto=c.lenient(IN_TRANSIT, counterparty=_acquirer(doc), cash_flow_item=doc.get("cash_flow_item")))
    entry["content"] = "Зарахування коштів від еквайрера"
    return [entry]


@rule("НР-4", BANK_RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "from_acquirer" and _acquiring_sum(ctx.doc, "commission_amount", "bank_commission") > 0)
def rule_nr_4(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    commission = _acquiring_sum(doc, "commission_amount", "bank_commission")
    terminal = doc.get("acquiring_terminal")
    item = (frappe.db.get_value("Acquiring Terminal", terminal, "commission_expense_item") if terminal else None) or c.predefined_item("acquirer_commission")
    return [
        {
            "dr": "92",
            "dr_subconto": c.lenient("92", income_expense_item=item, department=doc.get("department")),
            "cr": IN_TRANSIT,
            "cr_subconto": c.lenient(IN_TRANSIT, counterparty=_acquirer(doc), cash_flow_item=doc.get("cash_flow_item")),
            "amount": c.base(doc, commission),
            "content": "Комісія еквайрингу",
        }
    ]


@rule("НР-5", BANK_RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "collection")
def rule_nr_5(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = c.d(doc.get("document_amount"))
    if amount <= 0:
        return []
    entry = bank_money_side(doc, "dr", c.base(doc, amount), amount)
    entry.update(cr=IN_TRANSIT, cr_subconto=c.lenient(IN_TRANSIT, cash_flow_item=doc.get("cash_flow_item")), content="Зарахування інкасованої готівки")
    return [entry]


@rule("НР-6", BANK_RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "loan_received" and not ctx.doc.get("loan"))
def rule_nr_6(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = c.d(doc.get("document_amount"))
    if amount <= 0:
        return []
    foreign = c.is_foreign(doc.get("currency"))
    loan = c.loan_account(doc.get("loan_contract"), foreign)
    entry = bank_money_side(doc, "dr", c.base(doc, amount), amount)
    entry.update(
        cr=loan,
        cr_subconto=c.lenient(loan, counterparty=doc.get("counterparty"), contract=doc.get("loan_contract")),
        content="Отримання кредиту",
    )
    if foreign:
        entry.update(currency_cr=doc.currency, currency_amount_cr=amount)
    return [entry]


def _sale_legs(doc):
    """(outgoing leg, incoming leg) of a sale of currency: the sold currency of `currency_account` and the proceeds on the
    account of the document; None without the currency account or the sold amount (T-2824)."""
    from beeone_app.ledger.postings import fx_exchange as fx

    sold = c.d(doc.get("currency_amount"))
    account = doc.get("currency_account")
    if not account or sold <= 0:
        return None
    currency = frappe.db.get_value("Bank Account", account, "currency")
    flow = doc.get("cash_flow_item")
    return fx.bank_leg(account, currency, sold, flow), fx.bank_leg(doc.get("bank_account"), doc.get("currency"), doc.get("document_amount"), flow)


@rule("НР-7", BANK_RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "currency_sale")
def rule_nr_7(ctx: PostingContext) -> list[dict]:
    from beeone_app.ledger.postings import fx_exchange as fx

    doc = ctx.doc
    amount = c.d(doc.get("document_amount"))
    if amount <= 0:
        return []
    legs = _sale_legs(doc)
    if legs:
        # the proceeds credit 334 in the currency sold, so that 334 closes by the leg of the sold currency
        return [fx.in_entry(legs[1], legs[0], c.base(doc, amount), doc.get("cash_flow_item")) | {"content": "Зарахування гривні від продажу валюти"}]
    entry = bank_money_side(doc, "dr", c.base(doc, amount), amount)
    entry.update(
        cr=CURRENCY_IN_TRANSIT,
        cr_subconto=c.lenient(CURRENCY_IN_TRANSIT, cash_flow_item=doc.get("cash_flow_item")),
        content="Зарахування гривні від продажу валюти",
    )
    return [entry]


@rule("НР-7б", BANK_RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "currency_sale" and bool(ctx.doc.get("currency_account")))
def rule_nr_7b(ctx: PostingContext) -> list[dict]:
    from beeone_app.ledger.postings import fx_exchange as fx

    doc = ctx.doc
    legs = _sale_legs(doc)
    if not legs:
        return []
    value = fx.nbu_value(legs[0]["currency"] or c.accounting_currency(), legs[0]["currency_amount"], doc.get("posting_date"))
    return [fx.out_entry(legs[0], value, doc.get("cash_flow_item")) | {"content": "Списання проданої валюти"}] if value else []


@rule("НР-7в", BANK_RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "currency_sale" and bool(ctx.doc.get("currency_account")))
def rule_nr_7v(ctx: PostingContext) -> list[dict]:
    from beeone_app.ledger.postings import fx_exchange as fx

    doc = ctx.doc
    legs = _sale_legs(doc)
    if not legs:
        return []
    sold = fx.nbu_value(legs[0]["currency"] or c.accounting_currency(), legs[0]["currency_amount"], doc.get("posting_date"))
    entry = fx.difference_entry(legs[0], sold, c.base(doc, doc.get("document_amount")), doc.get("cash_flow_item"))
    return [entry] if entry else []


@rule("НР-8", BANK_RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "other")
def rule_nr_8(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = c.d(doc.get("document_amount"))
    if amount <= 0:
        return []
    item = doc.get("income_expense_item")
    account = account_for("income_expense", doc.organization, obj=item).account
    entry = bank_money_side(doc, "dr", c.base(doc, amount), amount)
    entry.update(cr=account, cr_subconto=c.lenient(account, income_expense_item=item), content="Інше надходження на рахунок")
    return [entry]


@rule("НР-9", BANK_RECEIPT, when=lambda ctx: c.kind(ctx.doc) == "pfu_reimbursement")
def rule_nr_9(ctx: PostingContext) -> list[dict]:
    doc = ctx.doc
    amount = c.d(doc.get("document_amount"))
    if amount <= 0:
        return []
    entry = bank_money_side(doc, "dr", c.base(doc, amount), amount)
    entry.update(cr="377", cr_subconto=c.lenient("377", counterparty=doc.get("counterparty")), content="Відшкодування допомоги від ПФУ")
    return [entry]


# ---------------------------------------------------------------- Card Payment

c.settlement_rule(
    "ПК-1", CARD_PAYMENT, ("customer_payment",), (CUSTOMERS,), ("debt", "advance"), card_money_side, "dr", "Оплата покупця карткою"
)
c.settlement_rule(
    "ПК-2", CARD_PAYMENT, ("customer_refund",), (CUSTOMERS,), ("debt", "advance"), card_money_side, "cr", "Повернення оплати на картку"
)
