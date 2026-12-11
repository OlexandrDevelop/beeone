# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Period closing step К5 «Закриття рахунку 79» (BUH-117, docs/бухоблік/закриття-періоду.md, «К5»).

At the end of the closing period of the financial result the netted balance of 79 goes to retained earnings / uncovered
losses by one entry (Інструкція 291): the subaccounts 791, 792, 793 are first netted into the one whose balance has the sign
of the total (Дт 79х Кт 79у), then profit — Дт 79х Кт 441, loss — Дт 442 Кт 79х. So one closing never credits 441 and
debits 442 at once. The use of profit (443) and the profit tax (Дт 981 Кт 641) are manual operations.
"""

from decimal import Decimal
from typing import NamedTuple

import frappe
from frappe.utils import get_last_day, getdate

from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.doctype.ledger_period_closing.ledger_period_closing_form import (
    _result_closing_period,
    step5_needed,
)
from beeone_app.ledger.entry_writer import write_entries
from beeone_app.ledger.queries import entry_balances

RULE_CODE = "К5"
ACCOUNTS = ("791", "792", "793")
PROFIT_ACCOUNT, LOSS_ACCOUNT = "441", "442"
SLOTS = (1, 2, 3)


class StepResult(NamedTuple):
    state: str
    messages: list
    entries_count: int = 0
    entries_amount: Decimal = Decimal(0)


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _last_day(doc):
    return getdate(get_last_day(getdate(doc.period)))


def is_needed(doc) -> bool:
    """К5 runs when the month is the end of the closing period of the financial result (policy of the organization)."""
    return step5_needed(_result_closing_period(doc.organization, doc.period), doc.period)


def _entry(account_dr, account_cr, amount, content) -> dict:
    return {"account_dr": account_dr, "account_cr": account_cr, "amount": amount, "content": content, "rule_code": RULE_CODE}


def build_entries(doc) -> list[dict]:
    """The subaccounts of 79 netted into one, then one entry of the total balance of 79 to 441 or 442."""
    balances = dict.fromkeys(ACCOUNTS, Decimal(0))
    for row in entry_balances(doc.organization, list(ACCOUNTS), _last_day(doc)):
        if row["account"] in balances:
            balances[row["account"]] += _d(row["amount"])
    # balance is signed in the debit direction: credit (profit) is negative
    total = sum(balances.values(), Decimal(0))
    if not total:
        # the subaccounts net to zero: they are closed against each other, nothing goes to 44
        total_sign = 0
    else:
        total_sign = 1 if total > 0 else -1
    # the subaccount that collects the balance: the largest one with the sign of the total (791 when they net to zero)
    same_sign = [account for account in ACCOUNTS if balances[account] * total_sign > 0]
    collector = max(same_sign, key=lambda account: abs(balances[account])) if same_sign else ACCOUNTS[0]
    entries = []
    for account in ACCOUNTS:
        balance = balances[account]
        if account == collector or not balance:
            continue
        # a debit balance of the subaccount moves to the debit of the collector, a credit one to its credit
        if balance > 0:
            entries.append(_entry(collector, account, balance, f"Згортання сальдо рахунку {account}"))
        else:
            entries.append(_entry(account, collector, -balance, f"Згортання сальдо рахунку {account}"))
    if total < 0:
        entries.append(_entry(collector, PROFIT_ACCOUNT, -total, "Закриття рахунку 79"))
    elif total > 0:
        entries.append(_entry(LOSS_ACCOUNT, collector, total, "Закриття рахунку 79"))
    return entries


def _kept_entries(doc) -> list[dict]:
    """The entries of the other steps of the document: write_entries replaces the whole set of the registrar."""
    fields = [
        "account_dr", "account_cr", "amount", "qty_dr", "qty_cr", "currency_dr", "currency_cr",
        "currency_amount_dr", "currency_amount_cr", "content", "rule_code", "is_manual",
    ]
    for side in ("dr", "cr"):
        for slot in SLOTS:
            fields += [f"subconto_{side}_{slot}", f"subconto_{side}_kind_{slot}", f"subconto_{side}_doctype_{slot}"]
    rows = frappe.get_all(
        LEDGER_ENTRY,
        filters={"registrar_type": doc.doctype, "registrar": doc.name, "rule_code": ["!=", RULE_CODE]},
        fields=fields,
        order_by="line_no",
    )
    kept = []
    for row in rows:
        entry = {key: row[key] for key in fields if not key.startswith("subconto_")}
        for side in ("dr", "cr"):
            subconto = {}
            for slot in SLOTS:
                kind, value = row[f"subconto_{side}_kind_{slot}"], row[f"subconto_{side}_{slot}"]
                if not kind or not value:
                    continue
                doctype = row[f"subconto_{side}_doctype_{slot}"]
                subconto[kind] = (doctype, value) if frappe.get_cached_value("Subconto Kind", kind, "is_dynamic") else value
            entry[f"subconto_{side}"] = subconto
        kept.append(entry)
    return kept


def run_k5(doc) -> StepResult:
    """Close 79 on 441 or 442 at the end of the closing period; otherwise the step is «skipped» without entries.

    The entries of К5 are replaced, those of the other steps stay (the balances include the entries of К4 of the document).
    """
    if not is_needed(doc):
        return StepResult("skipped", [])
    entries = build_entries(doc)
    write_entries(doc, _kept_entries(doc) + entries)
    return StepResult("done", [], len(entries), sum((entry["amount"] for entry in entries), Decimal(0)))
