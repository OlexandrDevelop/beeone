# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""A5 «Курсові різниці при розрахунках» (docs/бухоблік/проводки-документів.md, BUH-203; НП(С)БО 21 п. 8).

When a payment settles a debt under a foreign-currency contract (not an advance), the debt is closed at its book value
(the accounting currency valuation at inception or last revaluation): the payment entry is written at the rate of the
payment and the difference between that amount and the book value of the settled part is posted on the date of the
payment (T-2823):
- in favour of the enterprise (a receivable settled at a higher rate or a payable at a lower rate): Дт settlement account
  Кт 714;
- not in favour: Дт 945 Кт settlement account.

The book value is the balance of the settlement account by the subconto of the payment entry (К; Д; ДР — the settlement
document under «за документами», the whole contract otherwise, as the entries keep it) before the moment of the document,
without its own entries. The subconto of the difference is that of the settlement account; its currency amount is 0.
The balance left at the end of the month is revalued by К2. A settlement under a contract in the accounting currency and
an advance give no difference. Content: «Курсова різниця при розрахунках».
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.ledger.chart import LEDGER_ENTRY

RULE_CODE = "А5"
CONTENT = "Курсова різниця при розрахунках"
GAIN_ACCOUNT = "714"
LOSS_ACCOUNT = "945"
CENT = Decimal("0.01")
SLOTS = (1, 2, 3)


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _accounting_currency() -> str:
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency") or "UAH"


def _value(value):
    """The stored value of a subconto: the name of a dynamic (DocType, name) pair."""
    return value[1] if isinstance(value, (tuple, list)) else value


def book_balance(doc, account: str, subconto: dict) -> tuple[Decimal, Decimal]:
    """(amount, currency amount), debit minus credit, of ``account`` by every value of ``subconto`` before the moment of
    ``doc``; the entries of ``doc`` itself are left out (a re-posting)."""
    from frappe.beeone.registers import posting

    moment = posting.document_moment(doc)
    values = {
        "organization": doc.organization,
        "account": account,
        "date": moment.date,
        "time": moment.time,
        "own_type": doc.doctype,
        "own": doc.name or "",
    }
    sides = {}
    for side in ("dr", "cr"):
        conditions = [f"account_{side} = %(account)s"]
        for index, (kind, value) in enumerate((subconto or {}).items()):
            values[f"kind{index}"], values[f"value{index}"] = kind, _value(value)
            slots = " or ".join(
                f"(subconto_{side}_kind_{slot} = %(kind{index})s and subconto_{side}_{slot} = %(value{index})s)"
                for slot in SLOTS
            )
            conditions.append(f"({slots})")
        sides[side] = " and ".join(conditions)
    found = frappe.db.sql(
        f"""select
            coalesce(sum(case when {sides['dr']} then amount else 0 end), 0)
              - coalesce(sum(case when {sides['cr']} then amount else 0 end), 0),
            coalesce(sum(case when {sides['dr']} then currency_amount_dr else 0 end), 0)
              - coalesce(sum(case when {sides['cr']} then currency_amount_cr else 0 end), 0)
        from `tab{LEDGER_ENTRY}`
        where organization = %(organization)s and (account_dr = %(account)s or account_cr = %(account)s)
          and (posting_date < %(date)s or (posting_date = %(date)s and coalesce(posting_time, '00:00:00') <= %(time)s))
          and not (registrar_type = %(own_type)s and registrar = %(own)s)""",
        values,
    )
    return (_d(found[0][0]), _d(found[0][1])) if found else (Decimal(0), Decimal(0))


def settlement_difference(doc, entry: dict, side: str) -> dict | None:
    """The entry of the exchange difference for the settlement ``side`` («dr» / «cr») of the payment ``entry``, or None.

    ``entry`` is a rule entry (``dr`` / ``cr``, ``{side}_subconto``, ``currency_{side}``, ``currency_amount_{side}``,
    ``amount``). Only the side that settles the balance gives a difference: the credit of a receivable (a debit balance),
    the debit of a payable (a credit balance); a payment above the balance values the balance only.
    """
    account = entry.get(side)
    currency = entry.get(f"currency_{side}")
    if not account or not currency or currency == _accounting_currency():
        return None
    paid_currency = abs(_d(entry.get(f"currency_amount_{side}")))
    paid = abs(_d(entry.get("amount")))
    if not paid_currency or not paid:
        return None
    subconto = dict(entry.get(f"{side}_subconto") or {})
    balance, balance_currency = book_balance(doc, account, subconto)
    receivable = balance_currency > 0
    if not balance_currency or (side == "cr") != receivable:
        return None
    settled = min(paid_currency, abs(balance_currency))
    valuation = abs(balance) if settled == abs(balance_currency) else _round(abs(balance) * settled / abs(balance_currency))
    if settled < paid_currency:
        paid = _round(paid * settled / paid_currency)
    # positive: in favour of the enterprise
    difference = paid - valuation if receivable else valuation - paid
    if not difference:
        return None
    out = {
        "amount": abs(difference),
        "content": CONTENT,
        f"currency_{'dr' if difference > 0 else 'cr'}": currency,
        f"currency_amount_{'dr' if difference > 0 else 'cr'}": Decimal(0),
    }
    if difference > 0:
        out.update(dr=account, dr_subconto=subconto, cr=GAIN_ACCOUNT, cr_subconto={})
    else:
        out.update(dr=LOSS_ACCOUNT, dr_subconto={}, cr=account, cr_subconto=subconto)
    return out


def settlement_differences(doc, entries: list[dict], side: str) -> list[dict]:
    """The differences of every settlement entry of a payment (see ``settlement_difference``)."""
    found = (settlement_difference(doc, entry, side) for entry in entries or [])
    return [entry for entry in found if entry]
