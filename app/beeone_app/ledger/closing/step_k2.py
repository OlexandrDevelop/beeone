# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Period closing step К2 «Курсові різниці» (BUH-114, docs/бухоблік/закриття-періоду.md, «К2»).

The monetary currency balances at the end of the month are revalued at the rate of the last day of the month; the difference
goes to 714/945 (operating) or 744/974 (loans and borrowings 502, 506, 602).
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

import frappe
from frappe.utils import get_last_day, getdate

from beeone_app.company.currency_rates import require_rate
from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.entry_writer import write_entries
from beeone_app.ledger.queries import entry_balances

RULE_CODE = "К2"
# the monetary accounts of the step; the advances 371 and 681 are not monetary and are not revalued
OPERATING_ACCOUNTS = ("302", "312", "334", "362", "632", "372", "377", "685")
LOAN_ACCOUNTS = ("502", "506", "602")
ACCOUNTS = OPERATING_ACCOUNTS + LOAN_ACCOUNTS
GAIN, LOSS = "714", "945"
LOAN_GAIN, LOAN_LOSS = "744", "974"
CENT = Decimal("0.01")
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


def _currency_accounts() -> list[str]:
    """Accounts of the step that keep the currency accounting in the chart (377 is not one in the standard chart).

    A subaccount of an account of the step is one too (3722, 6852 …, T-2557); a group has no entries of its own.
    """
    rows = frappe.get_all(
        "Ledger Account",
        filters={"currency_accounting": 1, "is_group": 0},
        fields=["name", "parent_account"],
    )
    return sorted(r.name for r in rows if r.name in ACCOUNTS or r.parent_account in ACCOUNTS)


def _format_rate(rate) -> str:
    """41 -> «41,00»; the rate has up to four decimals, the trailing zeros after the second are dropped."""
    text = f"{_d(rate):.4f}".rstrip("0")
    integer, _dot, fraction = text.partition(".")
    return f"{integer},{fraction.ljust(2, '0')}"


def _doctype_of(kind: str, value: str) -> str | None:
    """DocType of the value of a dynamic subconto kind, read from the entries (the balances keep no DocType)."""
    for side in ("dr", "cr"):
        for slot in SLOTS:
            found = frappe.db.get_value(
                LEDGER_ENTRY,
                {f"subconto_{side}_kind_{slot}": kind, f"subconto_{side}_{slot}": value},
                f"subconto_{side}_doctype_{slot}",
            )
            if found:
                return found
    return None


def _subconto(types, values) -> dict:
    """Subconto of the entry side from the kinds and values of the balance (a dynamic kind is a (DocType, value) pair)."""
    result = {}
    for kind, value in zip(types, values):
        if not kind or not value:
            continue
        if frappe.get_cached_value("Subconto Kind", kind, "is_dynamic"):
            result[kind] = (_doctype_of(kind, value), value)
        else:
            result[kind] = value
    return result


def build_entries(doc) -> list[dict]:
    """The entries of К2 for the closing document: one per (account, subconto, currency) with a non-zero difference."""
    last_day = _last_day(doc)
    accounts = _currency_accounts()
    entries = []
    for row in entry_balances(doc.organization, accounts, last_day):
        currency = row.get("currency")
        if not currency:
            continue
        slice_ = require_rate(currency, last_day)
        new_value = (_d(row["currency_amount"]) * _d(slice_["rate"]) / (_d(slice_["multiplicity"]) or 1)).quantize(
            CENT, rounding=ROUND_HALF_UP
        )
        # signed in the debit direction: positive — the debit grows
        difference = new_value - _d(row["amount"])
        if not difference:
            continue
        loan = row["account"] in LOAN_ACCOUNTS
        gain, loss = (LOAN_GAIN, LOAN_LOSS) if loan else (GAIN, LOSS)
        subconto = _subconto(row["types"], row["subs"])
        entry = {
            "amount": abs(difference),
            "currency_dr": currency,
            "currency_cr": currency,
            "currency_amount_dr": 0,
            "currency_amount_cr": 0,
            "content": f"Курсова різниця, {currency}, курс {_format_rate(slice_['rate'])}",
            "rule_code": RULE_CODE,
        }
        if difference > 0:
            entry |= {"account_dr": row["account"], "account_cr": gain, "subconto_dr": subconto}
        else:
            entry |= {"account_dr": loss, "account_cr": row["account"], "subconto_cr": subconto}
        entries.append(entry)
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


def run_k2(doc) -> StepResult:
    """Revalue the monetary currency balances at the end of the month and write the differences as entries of the document.

    The entries of К2 are replaced, those of the other steps stay. A missing rate raises (the step goes to «Помилка»).
    """
    entries = build_entries(doc)
    write_entries(doc, _kept_entries(doc) + entries)
    return StepResult("done", [], len(entries), sum((entry["amount"] for entry in entries), Decimal(0)))
