# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Period closing step К4 «Закриття доходів і витрат» (BUH-116, docs/бухоблік/закриття-періоду.md, «К4»).

The accounts of classes 7 and 9 (except 91, closed by К3) are closed for the month to 791 / 792 / 793. The turnover of the
month is read per (account, subconto); a debit balance goes Дт 79х Кт account, a credit one Дт account Кт 79х (so an
opposite balance is closed symmetrically). The subconto of the closed account is carried into the entry, 79х has none.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

import frappe
from frappe.utils import get_first_day, get_last_day, getdate

from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.entry_writer import write_entries
from beeone_app.ledger.queries import turnover

RULE_CODE = "К4"
OPERATING, FINANCIAL, OTHER = "791", "792", "793"
CENT = Decimal("0.01")
SLOTS = (1, 2, 3)

# account -> the result account it is closed to; 91 and 23 are not closed here (К3)
TARGETS = {
    **dict.fromkeys(("701", "702", "703", "704"), OPERATING),
    **dict.fromkeys(("901", "902", "903", "943"), OPERATING),
    **dict.fromkeys(("92", "93", "942", "944", "945", "947", "948", "949"), OPERATING),
    **dict.fromkeys(("711", "712", "714", "715", "716", "719"), OPERATING),
    # 73 with its subaccounts (T-2557): asked together, every subaccount is closed by its own entry
    **dict.fromkeys(("73", "731", "732", "733"), FINANCIAL),
    **dict.fromkeys(("951", "952"), FINANCIAL),
    **dict.fromkeys(("742", "744", "746"), OTHER),
    **dict.fromkeys(("972", "974", "976", "977"), OTHER),
    "981": OPERATING,
}


class StepResult(NamedTuple):
    state: str
    messages: list
    entries_count: int = 0
    entries_amount: Decimal = Decimal(0)


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _subconto_kinds(account: str) -> list[str]:
    """The subconto kinds of the account in the order of the slots."""
    return frappe.get_all(
        "Ledger Account Subconto", filters={"parent": account}, order_by="idx", pluck="subconto_kind"
    )


def _subconto(account: str, values, kinds_cache: dict) -> dict:
    """Subconto of the entry side: the kinds of the account with the values of the balance (empty ones are skipped)."""
    if account not in kinds_cache:
        kinds_cache[account] = _subconto_kinds(account)
    result = {}
    for kind, value in zip(kinds_cache[account], values):
        if not kind or not value:
            continue
        # the kinds of the classes 7 and 9 are plain references; a dynamic one is a (DocType, value) pair
        if frappe.get_cached_value("Subconto Kind", kind, "is_dynamic"):
            result[kind] = (_doctype_of(kind, value), value)
        else:
            result[kind] = value
    return result


def _doctype_of(kind: str, value: str) -> str | None:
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


def build_entries(doc) -> list[dict]:
    """The entries of К4 from the turnover of the month; the entries of К4 itself must not be in the register yet."""
    first_day = getdate(get_first_day(getdate(doc.period)))
    last_day = getdate(get_last_day(first_day))
    kinds_cache: dict = {}
    entries = []
    for row in sorted(
        turnover(doc.organization, list(TARGETS), first_day, last_day, levels=SLOTS),
        key=lambda r: (r["account"], r["levels"]),
    ):
        account = row["account"]
        balance = (_d(row["debit"]) - _d(row["credit"])).quantize(CENT, rounding=ROUND_HALF_UP)
        if not balance or account not in TARGETS:
            continue
        subconto = _subconto(account, row["levels"], kinds_cache)
        entry = {
            "amount": abs(balance),
            "content": f"Закриття рахунку {account}",
            "rule_code": RULE_CODE,
        }
        if balance > 0:
            entry |= {"account_dr": TARGETS[account], "account_cr": account, "subconto_cr": subconto}
        else:
            entry |= {"account_dr": account, "account_cr": TARGETS[account], "subconto_dr": subconto}
        entries.append(entry)
    return entries


def run_k4(doc) -> StepResult:
    """Close the income and expense accounts of the month to 791 / 792 / 793 and write the entries of the document.

    The entries of К4 are replaced, those of the other steps stay. The set without К4 is written first, so that the
    turnover read for the step does not include its own earlier entries.
    """
    kept = _kept_entries(doc)
    write_entries(doc, kept)
    entries = build_entries(doc)
    write_entries(doc, kept + entries)
    return StepResult("done", [], len(entries), sum((entry["amount"] for entry in entries), Decimal(0)))
