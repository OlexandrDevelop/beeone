# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-153 formula engine of the financial statement F1 «Баланс» (docs/бухоблік/звіт-ф1-баланс.md › Позначення у формулах).

Notation of the line catalog (BUH-151, BUH-152): ``СД(р)``, ``СК(р)``, ``РСД(р)``, ``РСК(р)``, line references ``[код]``,
the signs ``+`` and ``−``, the constant ``0``, the special term ``unclosed_result`` and the condition
``РСД(641) за податком income_tax``. Balances are at the end of the day of the column date, for one organization.

``evaluate`` is the engine; ``evaluate_columns`` gives both columns of the report (``opening``, ``closing``).
"""

import datetime
import re
from decimal import Decimal

import frappe
from frappe.utils import getdate

from beeone_app.ledger.queries import entry_balances

ZERO = Decimal(0)

# Kinds of subconto along which the expanded balance is taken, by the account code prefix (the first match wins).
# ``account`` is the subaccount itself: 643 / 644 are shown by the side of the balance of each of 6431…6443 (T-2814);
# 372 is taken by the employee and the subaccount: 3721 (UAH) and 3722 (currency) of one employee are different debts and are
# not offset, a debit goes to 1155, a credit to 1690 (НП(С)БО 10 п. 12, Інструкція 291; T-3038)
# 66 likewise: 661 / 662 / 663 of one employee are not offset, a debit goes to 1155, a credit to 1630 (НП(С)БО 1 п. 8; T-3047)
ACCOUNT = "account"
_EXPAND_KINDS = (
    ("372", ("employee", ACCOUNT)),
    ("643", (ACCOUNT,)),
    ("644", (ACCOUNT,)),
    ("64", ("tax_kind",)),
    ("66", ("employee", ACCOUNT)),
)
_DEFAULT_KINDS = ("counterparty", "contract")
TAX_KIND = "tax_kind"

# The advances lie on 36x / 63x together with the debt (T-2717): the expanded balance of a counterparty and contract is split
# into the debt and the advance by the balance of the type «Аванс» of the settlements register (T-2814). (prefix of the
# settlements account, register, the account of the advances of the old scheme, the side of the advance: -1 credit, 1 debit)
_SETTLEMENTS = (
    ("36", "Customer Settlements", "681", -1),
    ("63", "Supplier Settlements", "371", 1),
)

# 79 + classes 7 and 9 except 91 (the unclosed financial result of the year)
_RESULT_PREFIXES = ("79", "7", "9")
_RESULT_EXCLUDED = ("91",)

_TERM_RE = re.compile(
    r"\s*(?P<sign>[+−-])?\s*(?:"
    r"(?P<func>СД|СК|РСД|РСК)\(\s*(?P<account>\d+)\s*\)(?:\s+за\s+податком\s+(?P<tax>\w+))?"
    r"|\[(?P<ref>\d+)\]"
    r"|(?P<special>unclosed_result)"
    r"|(?P<number>\d+(?:\.\d+)?)"
    r")\s*"
)


def opening_date(report_date) -> datetime.date:
    """The opening column is the end of the day of 31 December of the previous year."""
    return datetime.date(getdate(report_date).year - 1, 12, 31)


def _norm(line):
    """A catalog line is a tuple (code, name, formula, section, brackets) or a dict with the same keys."""
    if isinstance(line, dict):
        return str(line["code"]), line["formula"], bool(line.get("brackets"))
    code, _name, formula, _section, brackets = line
    return str(code), formula, bool(brackets)


def parse_formula(formula: str) -> list[dict]:
    """Split a formula into signed terms; raises ``ValueError`` for anything that is not in the notation."""
    text = str(formula).strip()
    terms, pos = [], 0
    while pos < len(text):
        match = _TERM_RE.match(text, pos)
        if not match or match.end() == pos:
            raise ValueError(f"Cannot parse formula {formula!r} at position {pos}")
        sign = -1 if match["sign"] in ("−", "-") else 1
        if terms and match["sign"] is None:
            raise ValueError(f"Missing sign in formula {formula!r} at position {pos}")
        term = {"sign": sign}
        if match["func"]:
            term.update(func=match["func"], account=match["account"], tax=match["tax"])
        elif match["ref"]:
            term["ref"] = match["ref"]
        elif match["special"]:
            term["special"] = match["special"]
        else:
            term["number"] = Decimal(match["number"])
        terms.append(term)
        pos = match.end()
    if not terms:
        raise ValueError("Empty formula")
    return terms


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _prefix_accounts(all_accounts, prefix, excluded=()):
    return [a for a in all_accounts if a.startswith(prefix) and not any(a.startswith(x) for x in excluded)]


def _kinds_for(account):
    for prefix, kinds in _EXPAND_KINDS:
        if account.startswith(prefix):
            return kinds
    return _DEFAULT_KINDS


def _expansion_key(row, kinds):
    """The balance of a row is taken along ``kinds``; without them — along the first subconto of the account."""
    if kinds == (ACCOUNT,):
        return ((ACCOUNT, row["account"]),)
    by_kind = {}
    for kind, sub in zip(row["types"], row["subs"]):
        if kind and kind not in by_kind:
            by_kind[kind] = sub
    key = tuple((kind, by_kind[kind]) for kind in kinds if kind in by_kind)
    if ACCOUNT in kinds:
        if len(key) == 0:
            return ((ACCOUNT, row["account"]),)
        return key + ((ACCOUNT, row["account"]),)
    if key:
        return key
    for kind, sub in zip(row["types"], row["subs"]):
        if kind:
            return ((kind, sub),)
    return ()


class _Balances:
    """Balances of one organization on one day; the rows are read once."""

    def __init__(self, organization, on_date, accounts):
        self.organization, self.on_date = organization, on_date
        self.all_accounts = accounts or []
        self.rows = entry_balances(organization, accounts, on_date) if accounts else []
        self._cache = {}
        self._advances = {}

    def _rows_of(self, code):
        return [r for r in self.rows if r["account"].startswith(code)]

    def collapsed(self, code) -> Decimal:
        """Debit minus credit of the account with its subaccounts, as one number."""
        return sum((_d(r["amount"]) for r in self._rows_of(code)), ZERO)

    def groups(self, code, tax=None) -> dict:
        """{expansion key: balance Дт − Кт} of the account with its subaccounts."""
        groups = {}
        for row in self._rows_of(code):
            if tax is not None and not any(kind == TAX_KIND and sub == tax for kind, sub in zip(row["types"], row["subs"])):
                continue
            key = _expansion_key(row, _kinds_for(row["account"]))
            groups[key] = groups.get(key, ZERO) + _d(row["amount"])
        return groups

    def expanded(self, code, tax=None):
        """(sum of debit balances, sum of credit balances) over the expansion keys of the account.

        On 36x / 63x a key gives both sides when the settlements register has an advance of the counterparty and contract
        besides the debt (НП(С)БО 10, 11: the receivables and the advances received are not offset), see ``_split``.
        """
        cache_key = (code, tax)
        if cache_key not in self._cache:
            debit = credit = ZERO
            settlements = next((s for s in _SETTLEMENTS if code.startswith(s[0])), None)
            for key, amount in self.groups(code, tax).items():
                if settlements:
                    key_debit, key_credit = self._split(key, amount, settlements)
                else:
                    key_debit, key_credit = max(amount, ZERO), max(-amount, ZERO)
                debit += key_debit
                credit += key_credit
            self._cache[cache_key] = (debit, credit)
        return self._cache[cache_key]

    def _split(self, key, amount, settlements):
        """(debit, credit) of the balance ``amount`` (Дт − Кт) of one counterparty and contract on 36x / 63x.

        The advance is the balance of the type «Аванс» of the register less the advance already on 681 / 371 for the same
        key; the side of the advance takes at least it, the other side the rest, so debit − credit stays ``amount``.
        """
        _prefix, register, advance_account, side = settlements
        parts = dict(key)
        pair = (parts.get("counterparty") or "", parts.get("contract") or "")
        advance = self.register_advances(register).get(pair, ZERO)
        if advance > 0:
            on_advance_account = self.groups(advance_account).get(key, ZERO) * side
            advance = max(advance - max(on_advance_account, ZERO), ZERO)
        if side < 0:
            credit = max(advance, -amount, ZERO)
            return amount + credit, credit
        debit = max(advance, amount, ZERO)
        return debit, debit - amount

    def register_advances(self, register) -> dict:
        """{(counterparty, contract): the balance of the advances} of the settlements register at the end of the day."""
        if register not in self._advances:
            rows = frappe.db.sql(
                f"""select counterparty, contract, direction, amount from `tab{register}`
                    where organization = %s and posting_date <= %s and settlement_type = 'advance'""",
                (self.organization, self.on_date),
                as_dict=True,
            )
            advances = {}
            for row in rows:
                pair = (row.counterparty or "", row.contract or "")
                sign = -1 if row.direction == "expense" else 1
                advances[pair] = advances.get(pair, ZERO) + sign * abs(_d(row.amount))
            self._advances[register] = advances
        return self._advances[register]

    def unclosed_result(self) -> Decimal:
        total = ZERO
        for row in self.rows:
            acc = row["account"]
            if any(acc.startswith(p) for p in _RESULT_PREFIXES) and not any(acc.startswith(x) for x in _RESULT_EXCLUDED):
                total += _d(row["amount"])
        return -total


def _term_value(term, balances: _Balances) -> Decimal:
    func = term["func"]
    code = term["account"]
    if func == "СД":
        return max(balances.collapsed(code), ZERO)
    if func == "СК":
        return max(-balances.collapsed(code), ZERO)
    debit, credit = balances.expanded(code, term["tax"])
    return debit if func == "РСД" else credit


def _accounts_needed(parsed, all_accounts):
    needed = set()
    for terms in parsed.values():
        for term in terms:
            if "account" in term:
                needed.update(_prefix_accounts(all_accounts, term["account"]))
            elif term.get("special"):
                for prefix in _RESULT_PREFIXES:
                    needed.update(_prefix_accounts(all_accounts, prefix, _RESULT_EXCLUDED))
    return sorted(needed)


def evaluate(lines, organization, on_date) -> dict[str, Decimal]:
    """Value of every line of the catalog at the end of ``on_date``; the lines are computed in the order of their dependencies."""
    parsed = {}
    for line in lines:
        code, formula, _brackets = _norm(line)
        parsed[code] = parse_formula(formula)
    all_accounts = frappe.get_all("Ledger Account", pluck="name")
    balances = _Balances(organization, getdate(on_date), _accounts_needed(parsed, all_accounts))
    balances.all_accounts = all_accounts

    values, active = {}, set()

    def value_of(code):
        if code in values:
            return values[code]
        if code not in parsed:
            raise ValueError(f"Formula refers to the unknown line {code}")
        if code in active:
            raise ValueError(f"Circular reference of the line {code}")
        active.add(code)
        total = ZERO
        for term in parsed[code]:
            if "ref" in term:
                amount = value_of(term["ref"])
            elif "special" in term:
                amount = balances.unclosed_result()
            elif "number" in term:
                amount = term["number"]
            else:
                amount = _term_value(term, balances)
            total += term["sign"] * amount
        active.discard(code)
        values[code] = total
        return total

    for code in parsed:
        value_of(code)
    return values


def evaluate_columns(lines, organization, report_date) -> dict[str, dict[str, Decimal]]:
    """``{code: {"opening": …, "closing": …}}``: opening on 31 December of the previous year, closing on ``report_date``."""
    opening = evaluate(lines, organization, opening_date(report_date))
    closing = evaluate(lines, organization, report_date)
    return {code: {"opening": opening[code], "closing": closing[code]} for code in closing}


def display_values(lines, values) -> dict[str, dict]:
    """Non-negative amount and the bracket mark of each line: «(1002)» lines are subtracted, a negative value is shown in brackets."""
    result = {}
    for line in lines:
        code, _formula, brackets = _norm(line)
        value = values[code]
        if isinstance(value, dict):
            result[code] = {
                col: {"value": abs(v), "brackets": brackets or v < 0}
                for col, v in value.items()
            }
        else:
            result[code] = {"value": abs(value), "brackets": brackets or value < 0}
    return result
