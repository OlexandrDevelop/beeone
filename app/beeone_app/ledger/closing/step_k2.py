# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Period closing step К2 «Курсові різниці» (BUH-114, docs/бухоблік/закриття-періоду.md, «К2»).

The monetary currency balances at the end of the month are revalued at the rate of the last day of the month; the difference
goes to 714/945 (operating) or 744/974 (loans and borrowings: classes 50, 60 and 61, the accrued interest 684 and the
short-term loans of the contract of a loan on 685, T-2824).

Before the revaluation the step carries the current portion of the long-term loans and of the finance lease from 50x / 531
to 611 / 612 («К2б», T-2824).

The accounts are the currency accounts of the chart (flag «валютний») of the monetary classes, the subaccounts of the user
included (T-2817). The advances are not monetary (НП(С)БО 21 п. 8): 371 and 681 are not revalued, and on the settlements 36x /
63x, where the advances lie together with the debt as in 1C (T-2717), only the debt part is: a balance of a settlement
document with the currency on the advance side (credit for the customers, debit for the suppliers) is an advance, as the
type «Аванс» of the settlement registers.
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

import frappe
from frappe.utils import add_months, get_last_day, getdate

from beeone_app.company.currency_rates import require_rate
from beeone_app.ledger.chart import LEDGER_ENTRY
from beeone_app.ledger.entry_writer import write_entries
from beeone_app.ledger.queries import entry_balances

RULE_CODE = "К2"
# the synthetic accounts of the monetary items; their currency accounts and subaccounts are revalued
MONETARY_CLASSES = ("30", "31", "33", "36", "37", "50", "60", "61", "63", "68")
# the advances given and received are not monetary and are not revalued
ADVANCE_ACCOUNTS = ("371", "681")
# loans and borrowings: the non-operating differences
LOAN_CLASSES = ("50", "60", "61", "684")
# 685 (the other creditors) is a loan account where the contract of the balance is the contract of a loan (T-2824)
LOAN_CONTRACT_CLASSES = ("685",)
# the settlements with the customers (debt on the debit) and the suppliers (debt on the credit) keep the advances too
CUSTOMER_CLASS, SUPPLIER_CLASS = "36", "63"
GAIN, LOSS = "714", "945"
LOAN_GAIN, LOAN_LOSS = "744", "974"
CENT = Decimal("0.01")
SLOTS = (1, 2, 3)
TRANSFER_CODE = "К2б"
# the writeoff of the expenses of the future periods (39) is a part of the step: T-2868, postings/deferred_expense.py
DEFERRED_CODE = "К2в"
# the long-term obligation account -> the account of its current portion (national / foreign currency)
CURRENT_PORTION = {"501": "611", "502": "612", "505": "611", "506": "612", "55": "611", "531": "611"}
CURRENT_ACCOUNTS = ("611", "612")


class StepResult(NamedTuple):
    state: str
    messages: list
    entries_count: int = 0
    entries_amount: Decimal = Decimal(0)


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _last_day(doc):
    return getdate(get_last_day(getdate(doc.period)))


def is_revalued(code) -> bool:
    """The account code belongs to a monetary class and is not an advance account (subaccounts by the code prefix)."""
    code = code or ""
    return code.startswith(MONETARY_CLASSES) and not code.startswith(ADVANCE_ACCOUNTS)


def _currency_accounts() -> list[str]:
    """Accounts of the step: the currency accounts of the chart of the monetary classes (377 is not one in the standard chart).

    A subaccount of the user at any level is one too (3722, 36211 …, T-2557); a group has no entries of its own.
    """
    rows = frappe.get_all(
        "Ledger Account",
        filters={"currency_accounting": 1, "is_group": 0},
        fields=["name", "code"],
    )
    return sorted(r.name for r in rows if is_revalued(r.code or r.name))


def _is_advance(code, currency_amount) -> bool:
    """A balance of 36x on the credit or of 63x on the debit in the currency: an advance received / given, not revalued.

    A balance without the currency (a paid position with a hryvnia remainder) is monetary and is closed.
    """
    if code.startswith(CUSTOMER_CLASS):
        return currency_amount < 0
    if code.startswith(SUPPLIER_CLASS):
        return currency_amount > 0
    return False


def _loan_contracts(organization) -> set:
    return {
        row.contract
        for row in frappe.get_all("Loan", filters={"organization": organization, "deletion_mark": 0}, fields=["contract"])
        if row.contract
    }


def _is_loan_balance(code, subconto, contracts) -> bool:
    """Loans and borrowings: classes 50, 60, 61, the interest 684 and 685 under the contract of a loan."""
    if code.startswith(LOAN_CLASSES):
        return True
    if not code.startswith(LOAN_CONTRACT_CLASSES):
        return False
    contract = subconto.get("contract")
    contract = contract[1] if isinstance(contract, (tuple, list)) else contract
    return contract in contracts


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
    codes = dict(frappe.get_all("Ledger Account", filters={"name": ["in", accounts]}, fields=["name", "code"], as_list=True))
    entries = []
    contracts = _loan_contracts(doc.organization)
    for row in entry_balances(doc.organization, accounts, last_day):
        currency = row.get("currency")
        if not currency:
            continue
        code = codes.get(row["account"]) or row["account"]
        if _is_advance(code, _d(row["currency_amount"])):
            continue
        slice_ = require_rate(currency, last_day)
        new_value = (_d(row["currency_amount"]) * _d(slice_["rate"]) / (_d(slice_["multiplicity"]) or 1)).quantize(
            CENT, rounding=ROUND_HALF_UP
        )
        # signed in the debit direction: positive — the debit grows
        difference = new_value - _d(row["amount"])
        if not difference:
            continue
        subconto = _subconto(row["types"], row["subs"])
        loan = _is_loan_balance(code, subconto, contracts)
        gain, loss = (LOAN_GAIN, LOAN_LOSS) if loan else (GAIN, LOSS)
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
        filters={"registrar_type": doc.doctype, "registrar": doc.name, "rule_code": ["not in", [RULE_CODE, TRANSFER_CODE, DEFERRED_CODE]]},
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


def _balance_sum(rows, account, contract, field) -> Decimal:
    total = Decimal(0)
    for row in rows:
        if row["account"] != account or not row.get("types"):
            continue
        values = dict(zip(row["types"], row["subs"]))
        if values.get("contract") == contract:
            total += _d(row[field])
    return total


def _due_principal(lease, last_day) -> Decimal:
    """The principal of the finance lease due within twelve months after ``last_day`` (from the schedule)."""
    horizon = add_months(last_day, 12)
    rows = frappe.get_all("Lease Schedule Row", filters={"parent": lease, "parenttype": "Lease Agreement"}, fields=["payment_date", "principal"])
    return sum((_d(r.principal) for r in rows if r.payment_date and last_day < getdate(r.payment_date) <= horizon), Decimal(0))


def _obligations(doc, last_day) -> list[dict]:
    """The long-term obligations of the organization: loans (the whole balance becomes current when the end date is within
    twelve months; the loan has no schedule) and finance leases (the principal of the schedule due within twelve months)."""
    horizon = add_months(last_day, 12)
    found = []
    loans = frappe.get_all(
        "Loan",
        filters={"organization": doc.organization, "term_kind": "long_term", "deletion_mark": 0},
        fields=["lender", "contract", "ledger_account", "end_date"],
    )
    for loan in loans:
        if loan.ledger_account in CURRENT_PORTION:
            due = None if not loan.end_date or getdate(loan.end_date) > horizon else True
            found.append({"account": loan.ledger_account, "counterparty": loan.lender, "contract": loan.contract, "due": due})
    leases = frappe.get_all(
        "Lease Agreement",
        filters={"organization": doc.organization, "lease_kind": "finance", "deletion_mark": 0},
        fields=["name", "counterparty", "contract"],
    )
    for lease in leases:
        found.append(
            {"account": "531", "counterparty": lease.counterparty, "contract": lease.contract, "due": _due_principal(lease.name, last_day)}
        )
    return found


def build_transfers(doc) -> list[dict]:
    """К2б: the current portion of the long-term loans and of the finance lease is carried from 50x / 531 to 611 / 612.

    The portion is brought to its target at the end of the month: the difference to the balance of 611 / 612 under the same
    contract is carried (a shortfall back to the long-term account). The target of a loan is the whole obligation when it
    ends within twelve months, of a lease — the principal of the schedule due within twelve months, not above the obligation.
    """
    last_day = _last_day(doc)
    obligations = _obligations(doc, last_day)
    if not obligations:
        return []
    accounts = sorted({o["account"] for o in obligations} | set(CURRENT_ACCOUNTS))
    rows = entry_balances(doc.organization, accounts, last_day)
    entries = []
    for obligation in obligations:
        long_account = obligation["account"]
        contract = obligation["contract"]
        foreign = long_account in ("502", "506")
        current = CURRENT_PORTION[long_account]
        long_amount = -_balance_sum(rows, long_account, contract, "amount")
        long_currency = -_balance_sum(rows, long_account, contract, "currency_amount")
        current_amount = -_balance_sum(rows, current, contract, "amount")
        current_currency = -_balance_sum(rows, current, contract, "currency_amount")
        total, total_currency = long_amount + current_amount, long_currency + current_currency
        if obligation["due"] is True:
            target, target_currency = max(total, Decimal(0)), max(total_currency, Decimal(0))
        elif obligation["due"]:
            target, target_currency = min(max(total, Decimal(0)), obligation["due"]), Decimal(0)
        else:
            target, target_currency = Decimal(0), Decimal(0)
        delta, delta_currency = target - current_amount, target_currency - current_currency
        if not delta and not delta_currency:
            continue
        entry = {
            "amount": abs(delta),
            "content": "Поточна заборгованість за довгостроковими зобов'язаннями",
            "rule_code": TRANSFER_CODE,
            "subconto_dr": _subconto(["counterparty", "contract"], [obligation["counterparty"], contract]),
        }
        entry["subconto_cr"] = entry["subconto_dr"]
        if delta >= 0:
            entry |= {"account_dr": long_account, "account_cr": current}
        else:
            entry |= {"account_dr": current, "account_cr": long_account}
        if foreign:
            currency = next((r["currency"] for r in rows if r["account"] in (long_account, current) and r.get("currency")), None)
            if currency:
                entry |= {
                    "currency_dr": currency, "currency_cr": currency,
                    "currency_amount_dr": abs(delta_currency), "currency_amount_cr": abs(delta_currency),
                }
        if not entry["amount"]:
            continue
        entries.append(entry)
    return entries


def build_deferred(doc) -> list[dict]:
    """К2в: the monthly writeoff of the expenses of the future periods, Дт expenses Кт 39, before К3 and К4 (П(С)БО 16 п. 7)."""
    from beeone_app.ledger.postings.deferred_expense import build_entries as deferred_entries

    last_day = _last_day(doc)
    return deferred_entries(doc, getdate(last_day).replace(day=1), last_day)


def run_k2(doc) -> StepResult:
    """Carry the current portion of the long-term obligations, revalue the monetary currency balances at the end of the
    month and write the differences as entries of the document.

    The entries of К2 and К2б are replaced, those of the other steps stay. A missing rate raises (the step goes to «Помилка»).
    """
    kept = _kept_entries(doc)
    write_entries(doc, kept)
    transfers = build_transfers(doc)
    if transfers:
        write_entries(doc, kept + transfers)
    deferred = build_deferred(doc)
    entries = build_entries(doc)
    write_entries(doc, kept + transfers + deferred + entries)
    written = entries + transfers + deferred
    return StepResult("done", [], len(written), sum((entry["amount"] for entry in written), Decimal(0)))
