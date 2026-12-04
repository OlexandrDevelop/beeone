# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Period closing step К3 «Розподіл виробничих витрат» (BUH-115, docs/бухоблік/закриття-періоду.md, «К3»).

(1) The debit balance of 91 goes to 23 between the nomenclature groups with an output in the month, in proportion to
the direct costs of the month (the debit turnover of 23 by group without the entries of К3); (2) the balance of 23 of the
service groups with the income 703 in the month is closed to 903; (3) the balance of 23 of the production groups without
output stays as work in progress.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate

from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.entry_writer import write_entries

RULE_CODE = "К3"
OVERHEAD, PRODUCTION, FINISHED, COST_OF_SERVICES, SERVICE_INCOME = "91", "23", "26", "903", "703"
GROUP, ITEM, DEPARTMENT = "item_category", "income_expense_item", "department"
CENT = Decimal("0.01")
SLOTS = (1, 2, 3)


class StepResult(NamedTuple):
    state: str
    messages: list
    entries_count: int = 0
    entries_amount: Decimal = Decimal(0)


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _slot(account: str, kind: str) -> int:
    """The subconto slot (1-based) of the kind on the account, from the chart."""
    kinds = frappe.get_all(
        "Ledger Account Subconto",
        filters={"parent": account, "parenttype": "Ledger Account"},
        pluck="subconto_kind",
        order_by="idx",
    )
    return kinds.index(kind) + 1


def _own_k3(doc) -> str:
    """SQL condition that leaves out the earlier entries of К3 of this document (they are replaced)."""
    return "not (registrar_type = %(rt)s and registrar = %(rn)s and rule_code = %(rule)s)"


def _params(doc, first_day, last_day) -> dict:
    return {
        "org": doc.organization, "first": first_day, "last": last_day,
        "rt": doc.doctype, "rn": doc.name, "rule": RULE_CODE,
    }


def _balances(doc, account: str, kinds: tuple, last_day) -> dict:
    """Debit-positive balance of the account at the end of the month by the subconto kinds, К3 of this document left out."""
    slots = [_slot(account, kind) for kind in kinds]
    result: dict = {}
    for key, amount in _grouped(account, kinds, slots, doc, last_day, "dr"):
        result[key] = result.get(key, Decimal(0)) + amount
    for key, amount in _grouped(account, kinds, slots, doc, last_day, "cr"):
        result[key] = result.get(key, Decimal(0)) - amount
    return result


def _grouped(account, kinds, slots, doc, last_day, side, first_day=None, corr=None):
    """(subconto tuple, sum) of the entries of the account on the side by the subconto kinds."""
    other = "cr" if side == "dr" else "dr"
    columns = ", ".join(f"subconto_{side}_{slot}" for slot in slots)
    where = f"organization = %(org)s and account_{side} = %(acc)s and posting_date <= %(last)s and {_own_k3(doc)}"
    values = {**_params(doc, first_day, last_day), "acc": account}
    if first_day:
        where += " and posting_date >= %(first)s"
    if corr:
        where += f" and account_{other} = %(corr)s"
        values["corr"] = corr
    rows = frappe.db.sql(
        f"select {columns}, sum(amount) from `tabLedger Entry` where {where} group by {columns}", values
    )
    return [(tuple(row[:-1]), _d(row[-1])) for row in rows]


def _split(total: Decimal, bases: list[tuple]) -> list[tuple]:
    """Share the total in proportion to the bases, to the cent; the last one takes the rest so that the sum is the total."""
    whole = sum((base for _key, base in bases), Decimal(0))
    shares, given = [], Decimal(0)
    for index, (key, base) in enumerate(bases):
        share = total - given if index == len(bases) - 1 else (total * base / whole).quantize(CENT, rounding=ROUND_HALF_UP)
        given += share
        shares.append((key, share))
    return shares


def _allocation_entries(doc, first_day, last_day, messages) -> tuple[list[dict], set]:
    """(1) 91 -> 23 between the groups with an output in the month; also returns those groups."""
    # (СДВ; П) of 91 and the groups of 23 in the order of the chart's slots
    overhead = _balances(doc, OVERHEAD, (ITEM, DEPARTMENT), last_day)
    group_slot = _slot(PRODUCTION, GROUP)
    released = {
        key[0]
        for key, amount in _grouped(
            PRODUCTION, (GROUP,), (group_slot,), doc, last_day, "cr", first_day=first_day, corr=FINISHED
        )
        if key[0] and amount > 0
    }
    direct = {
        key[0]: amount
        for key, amount in _grouped(PRODUCTION, (GROUP,), (group_slot,), doc, last_day, "dr", first_day=first_day)
        if key[0] in released and amount > 0
    }
    bases = sorted(direct.items())
    entries = []
    for (item, department), balance in sorted(overhead.items(), key=lambda pair: tuple(str(v) for v in pair[0])):
        if not balance:
            continue
        if balance < 0:
            messages.append(
                _("Кредитове сальдо рахунку 91 ({0}): розподіл не виконано").format(f"{-balance:.2f}".replace(".", ","))
            )
            continue
        if not bases:
            messages.append(
                _("Немає випуску продукції або бази розподілу: сальдо рахунку 91 ({0}) не розподілено").format(
                    f"{balance:.2f}".replace(".", ",")
                )
            )
            continue
        for group, share in _split(balance, bases):
            entries.append(
                {
                    "account_dr": PRODUCTION,
                    "account_cr": OVERHEAD,
                    "amount": share,
                    "subconto_dr": {GROUP: group, ITEM: item, DEPARTMENT: department},
                    "subconto_cr": {ITEM: item, DEPARTMENT: department},
                    "content": "Розподіл загальновиробничих витрат",
                    "rule_code": RULE_CODE,
                }
            )
    return entries, released


def _service_entries(doc, first_day, last_day, released) -> list[dict]:
    """(2) 23 of the service groups with the income 703 in the month -> 903."""
    income_slot = _slot(SERVICE_INCOME, GROUP)
    income_groups = {
        key[0]
        for key, amount in _grouped(
            SERVICE_INCOME, (GROUP,), (income_slot,), doc, last_day, "cr", first_day=first_day
        )
        if key[0] and amount > 0
    }
    balances = _balances(doc, PRODUCTION, (GROUP, ITEM, DEPARTMENT), last_day)
    entries = []
    for (group, item, department), balance in sorted(balances.items(), key=lambda pair: tuple(str(v) for v in pair[0])):
        if balance <= 0 or group not in income_groups or group in released:
            continue
        entries.append(
            {
                "account_dr": COST_OF_SERVICES,
                "account_cr": PRODUCTION,
                "amount": balance,
                "subconto_dr": {GROUP: group},
                "subconto_cr": {GROUP: group, ITEM: item, DEPARTMENT: department},
                "content": "Списання собівартості послуг і робіт",
                "rule_code": RULE_CODE,
            }
        )
    return entries


def build_entries(doc) -> tuple[list[dict], list]:
    """The entries of К3 for the closing document and the messages."""
    last_day = getdate(get_last_day(getdate(doc.period)))
    first_day = getdate(get_first_day(getdate(doc.period)))
    messages: list = []
    entries, released = _allocation_entries(doc, first_day, last_day, messages)
    entries += _service_entries(doc, first_day, last_day, released)
    return entries, messages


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


def run_k3(doc) -> StepResult:
    """Allocate 91 to 23 and close the services to 903; the entries of К3 are replaced, those of the other steps stay."""
    entries, messages = build_entries(doc)
    write_entries(doc, _kept_entries(doc) + entries)
    state = "warning" if messages else "done"
    return StepResult(state, messages, len(entries), sum((entry["amount"] for entry in entries), Decimal(0)))
