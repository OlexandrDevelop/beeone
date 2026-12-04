# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Period closing step К5 «Закриття рахунку 79» (BUH-117, docs/бухоблік/закриття-періоду.md, «К5»).

At the end of the closing period of the financial result the balance of each of 791, 792, 793 goes to retained earnings /
uncovered losses: credit balance (profit) — Дт 79х Кт 441, debit balance (loss) — Дт 442 Кт 79х. 441 and 442 are not netted;
the use of profit (443) and the profit tax (Дт 981 Кт 641) are manual operations.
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


def build_entries(doc) -> list[dict]:
    """One entry per subaccount of 79 with a non-zero balance at the end of the month; the balance of each is taken separately."""
    balances = dict.fromkeys(ACCOUNTS, Decimal(0))
    for row in entry_balances(doc.organization, list(ACCOUNTS), _last_day(doc)):
        if row["account"] in balances:
            balances[row["account"]] += _d(row["amount"])
    entries = []
    for account in ACCOUNTS:
        balance = balances[account]
        if not balance:
            continue
        # balance is signed in the debit direction: credit (profit) is negative
        if balance < 0:
            account_dr, account_cr = account, PROFIT_ACCOUNT
        else:
            account_dr, account_cr = LOSS_ACCOUNT, account
        entries.append(
            {
                "account_dr": account_dr,
                "account_cr": account_cr,
                "amount": abs(balance),
                "content": f"Закриття рахунку {account}",
                "rule_code": RULE_CODE,
            }
        )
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
    """Close 791, 792, 793 on 441/442 at the end of the closing period; otherwise the step is «skipped» without entries.

    The entries of К5 are replaced, those of the other steps stay (the balances include the entries of К4 of the document).
    """
    if not is_needed(doc):
        return StepResult("skipped", [])
    entries = build_entries(doc)
    write_entries(doc, _kept_entries(doc) + entries)
    return StepResult("done", [], len(entries), sum((entry["amount"] for entry in entries), Decimal(0)))
