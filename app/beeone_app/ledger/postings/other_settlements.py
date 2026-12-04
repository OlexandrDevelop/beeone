# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Posting rules of the kind «Інші розрахунки з контрагентами» of the money documents: ІР-1, ІР-2 (BUH-221).

Source of truth: docs/бухоблік/проводки-документів.md («Таблиця „документ → проводки“ › гроші»).

- ІР-1 (Cash Receipt, Bank Receipt): Дт 301 / 302 or 311 / 312 Кт `ledger_account` (К = `counterparty`; Д = `other_contract`).
- ІР-2 (Cash Payment, Bank Payment): Дт `ledger_account` (К; Д) Кт 301 / 302 or 311 / 312.
One entry of `document_amount` (А3); the bank / cash side carries the currency amount of a foreign currency document.
"""

from beeone_app.ledger.postings import PostingContext, rule
from beeone_app.ledger.postings import common as c
from beeone_app.ledger.postings.money_bank import bank_money_side
from beeone_app.ledger.postings.money_cash import cash_money_side

KIND = "other_settlements"

# DocType -> (money side of the entry, side of the money account)
RECEIPTS = {"Cash Receipt": cash_money_side, "Bank Receipt": bank_money_side}
PAYMENTS = {"Cash Payment": cash_money_side, "Bank Payment": bank_money_side}


def _entry(doc, money_side, money: str, other: str, content: str) -> list[dict]:
    """The money account on ``money`` side, the settlement account of the document on ``other``."""
    account = doc.get("ledger_account")
    amount = c.d(doc.get("document_amount"))
    if not account or amount <= 0:
        return []
    values = {"counterparty": doc.get("counterparty")}
    if doc.get("other_contract"):
        values["contract"] = doc.get("other_contract")
    entry = money_side(doc, money, c.base(doc, amount), amount)
    entry.update({other: account, f"{other}_subconto": c.lenient(account, **values), "content": content})
    return [entry]


def _register(code: str, doctypes: dict, money: str, other: str, content: str) -> None:
    for doctype, money_side in doctypes.items():

        def func(ctx: PostingContext, money_side=money_side) -> list[dict]:
            return _entry(ctx.doc, money_side, money, other, content)

        rule(code, doctype, when=lambda ctx: c.kind(ctx.doc) == KIND)(func)


_register("ІР-1", RECEIPTS, "dr", "cr", "Інші розрахунки: надходження")
_register("ІР-2", PAYMENTS, "cr", "dr", "Інші розрахунки: виплата (дивіденди, лізинг, позики, митниця)")
