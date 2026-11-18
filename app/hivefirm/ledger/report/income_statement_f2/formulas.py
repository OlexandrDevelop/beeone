# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-163: formula engine of the «Income Statement F2» — net turnovers ЧК/ЧД without closing entries.

Source of truth: docs/бухоблік/звіт-ф2-фінансові-результати.md › «Позначення у формулах».

ЧК(р) = Σ Кт − Σ Дт, ЧД(р) = Σ Дт − Σ Кт of the account р with its subaccounts for the period, leaving out the entries
in correspondence with account 79 (steps К4, К5 of the period closing) and the entries between subaccounts of the same
account. The VAT from income (Дт 70х Кт 643) is an ordinary debit turnover of 70х, so it reduces ЧК(70х).

Formula notation (data of BUH-161, BUH-162): ЧК(р), ЧД(р), ``ЧК(р) за статтею <item>``, line references ``[код]``,
``max(a, b)``, numbers, ``+``, ``−``, ``*``. The lines of section III (expense elements, BUH-165) are not evaluated here.
"""

import re

import frappe
from frappe import _
from frappe.beeone import accounting_query as aq
from frappe.utils import add_days, flt, getdate

REGISTER = "Ledger Entry"
CLOSING_ACCOUNT = "79"
ITEM_KIND = "income_expense_item"
SECTION_ELEMENTS = "III"

_TOKEN = re.compile(
    r"\s*(?:"
    r"(?P<turn>Ч[КД])\(\s*(?P<acc>\d+)\s*\)(?:\s+за\s+статтею\s+(?P<item>[\w.-]+))?"
    r"|\[(?P<ref>\d+)\]"
    r"|(?P<num>\d+(?:\.\d+)?)"
    r"|(?P<fn>max)\b"
    r"|(?P<op>[-−+*(),])"
    r")"
)


# ---------------------------------------------------------------- lines

def _normalize(lines):
    """[(code, formula, item)] from the catalog tuples ``(code, name, formula, section, brackets, extra)`` or dicts.

    ``extra`` of section I is the income item restricting the 746 turnover (2241); of section III the expense element.
    """
    result = []
    for line in lines:
        if isinstance(line, dict):
            code, formula, section = line["code"], line["formula"], line.get("section")
            extra = line.get("income_item") or line.get("expense_element")
        else:
            code, _name, formula, section, _brackets, extra = line
        if section == SECTION_ELEMENTS:
            continue
        result.append((str(code), formula, extra))
    return result


def _dependencies(formula):
    return {m.group("ref") for m in _TOKEN.finditer(formula) if m.group("ref")}


def _order(lines):
    """Codes ordered so that a line goes after the lines it refers to."""
    by_code = {code: (formula, item) for code, formula, item in lines}
    ordered, state = [], {}

    def visit(code, path):
        if state.get(code) == 2:
            return
        if state.get(code) == 1:
            frappe.throw(_("Циклічне посилання в формулах рядків: {0}").format(" → ".join(path + [code])))
        state[code] = 1
        for ref in sorted(_dependencies(by_code[code][0])):
            if ref not in by_code:
                frappe.throw(_("Формула рядка {0} посилається на невідомий рядок {1}").format(code, ref))
            visit(ref, path + [code])
        state[code] = 2
        ordered.append(code)

    for code in by_code:
        visit(code, [])
    return ordered


# ---------------------------------------------------------------- turnovers

class _Turnovers:
    """Net turnovers of one organization and period, read once per (account, item)."""

    def __init__(self, organization, date_from, date_to):
        self.organization = organization
        self.begin = getdate(date_from)
        self.end = add_days(getdate(date_to), 1)  # the platform takes the end as exclusive
        self.accounts = None
        self.cache = {}

    def _chart(self):
        if self.accounts is None:
            rows = frappe.get_all("Ledger Account", fields=["name", "parent_account"])
            self.accounts = {row.name: row.parent_account for row in rows}
        return self.accounts

    def _with_subaccounts(self, root):
        """The account with its subaccounts: by the tree and by the code prefix (7021 is a subaccount of 702)."""
        chart = self._chart()
        codes = {code for code in chart if code.startswith(root)}
        grew = True
        while grew:
            grew = False
            for code, parent in chart.items():
                if parent in codes and code not in codes:
                    codes.add(code)
                    grew = True
        return codes

    def _item_slots(self, codes):
        """{account: 0-based subconto slot of «Статті доходів і витрат»} of the accounts that have it."""
        slots = {}
        for code in codes:
            kinds = frappe.get_all(
                "Ledger Account Subconto", filters={"parent": code, "parenttype": "Ledger Account"},
                fields=["subconto_kind"], order_by="idx",
            )
            for index, row in enumerate(kinds):
                if row.subconto_kind == ITEM_KIND:
                    slots[code] = index
                    break
        return slots

    def _items(self, item):
        """Names of the Income Expense Items for a predefined id (``charity_aid``) or a code."""
        names = frappe.get_all("Income Expense Item", filters={"predefined_id": item}, pluck="name")
        return names or [item]

    def credit_minus_debit(self, root, item=None):
        key = (root, item)
        if key not in self.cache:
            self.cache[key] = self._read(root, item)
        return self.cache[key]

    def _read(self, root, item):
        codes = self._with_subaccounts(root)
        if not codes:
            return 0.0
        if item is None:
            groups = [aq.Group(sorted(codes))]
        else:
            slots = self._item_slots(codes)
            values = self._items(item)
            by_slot = {}
            for code, slot in slots.items():
                by_slot.setdefault(slot, []).append(code)
            groups = [aq.Group(sorted(accs), filters=[(slot, values)]) for slot, accs in by_slot.items()]
            if not groups:
                return 0.0
        result = aq.acc_corr_turnover(REGISTER, self.begin, self.end, groups, organizations=[self.organization])
        total = 0.0
        for (account, corr), (debit, credit) in result.items():
            if corr and (corr == CLOSING_ACCOUNT or corr.startswith(CLOSING_ACCOUNT) or corr in codes):
                continue  # closing entries (К4, К5) and moves between subaccounts of the same account
            total += flt(credit) - flt(debit)
        return total


# ---------------------------------------------------------------- parser

class _Parser:
    def __init__(self, formula, turnovers, values, code, item):
        self.formula, self.turnovers, self.values, self.code, self.line_item = formula, turnovers, values, code, item
        self.tokens = self._tokenize(formula)
        self.pos = 0

    def _error(self):
        frappe.throw(_("Неприпустима формула рядка {0}: {1}").format(self.code, self.formula))

    def _tokenize(self, formula):
        tokens, pos = [], 0
        while pos < len(formula) and formula[pos:].strip():
            match = _TOKEN.match(formula, pos)
            if not match:
                self._error()
            tokens.append(match)
            pos = match.end()
        return tokens

    def _peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _is_op(self, token, *ops):
        return token is not None and token.group("op") in ops

    def parse(self):
        value = self._sum()
        if self._peek() is not None:
            self._error()
        return value

    def _sum(self):
        value = self._product()
        while self._is_op(self._peek(), "+", "−", "-"):
            sign = self.tokens[self.pos].group("op")
            self.pos += 1
            term = self._product()
            value = value + term if sign == "+" else value - term
        return value

    def _product(self):
        value = self._atom()
        while self._is_op(self._peek(), "*"):
            self.pos += 1
            value *= self._atom()
        return value

    def _atom(self):
        token = self._peek()
        if token is None:
            self._error()
        self.pos += 1
        if token.group("turn"):
            return self._turnover(token)
        if token.group("ref"):
            return self.values[token.group("ref")]
        if token.group("num"):
            return float(token.group("num"))
        if token.group("fn"):
            return self._max()
        if self._is_op(token, "("):
            value = self._sum()
            self._expect(")")
            return value
        if self._is_op(token, "−", "-"):
            return -self._atom()
        self._error()

    def _expect(self, op):
        token = self._peek()
        if not self._is_op(token, op):
            self._error()
        self.pos += 1

    def _max(self):
        self._expect("(")
        args = [self._sum()]
        while self._is_op(self._peek(), ","):
            self.pos += 1
            args.append(self._sum())
        self._expect(")")
        return max(args)

    def _turnover(self, token):
        item = token.group("item")
        if item is None:
            item = self.line_item  # the catalog keeps the article condition of 2241 beside the formula
        net = self.turnovers.credit_minus_debit(token.group("acc"), item)
        return net if token.group("turn") == "ЧК" else -net


def evaluate(lines, organization, date_from, date_to):
    """{line code: value} of the lines for the organization and the period [date_from, date_to].

    The values are net turnovers combined by the formulas, rounded to 2 decimals; the sign is the arithmetic one
    (the brackets of expense lines are presentation only).
    """
    lines = _normalize(lines)
    by_code = {code: (formula, item) for code, formula, item in lines}
    turnovers = _Turnovers(organization, date_from, date_to)
    values = {}
    for code in _order(lines):
        formula, item = by_code[code]
        values[code] = flt(_Parser(formula, turnovers, values, code, item).parse(), 2)
    return values
