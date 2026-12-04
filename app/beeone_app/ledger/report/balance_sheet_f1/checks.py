# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-158 checks of the financial statement F1 «Баланс» (docs/бухоблік/звіт-ф1-баланс.md › Перевірка правильності).

``run(result, filters)`` returns a list of messages ``{"check", "level", "message", "column"}``; the level is ``error`` (red message
over the form), ``warning`` or ``info``. ``result`` is ``{code: {"opening": …, "closing": …}}`` with the exact values of
``formulas.evaluate_columns`` (or the report rows with ``line_code``/``opening``/``closing``; then the tolerance is the rounding of the unit).
"""

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import formatdate, getdate

from beeone_app.ledger.data.f1_lines_asset import F1_ASSET_LINES
from beeone_app.ledger.data.f1_lines_liability import F1_LIABILITY_LINES
from beeone_app.ledger.queries import entry_balances
from beeone_app.ledger.report.balance_sheet_f1.formulas import (
    _RESULT_EXCLUDED,
    _RESULT_PREFIXES,
    opening_date,
    parse_formula,
)

ZERO = Decimal(0)
EXACT_TOLERANCE = Decimal("0.005")
ERROR, WARNING, INFO = "error", "warning", "info"
COLUMNS = ("opening", "closing")

UNBALANCED = "Актив не дорівнює пасиву на {0}: різниця {1}"
SUB_CHECK = "Рядок {0} не збігається з розрахунком {1} на {2}: різниця {3}"
RESULT_CHANGE = "Зміна рядка 1420 за період ({0}) не дорівнює чистому фінансовому результату Ф2 ({1})"
NOT_IN_BALANCE = "Сальдо рахунку {0} не потрапило до балансу"

# (line, [(sign, line)], relation): the line equals the signed sum of the parts, or is not less than it
SUB_CHECKS = (
    ("1000", [(1, "1001"), (-1, "1002")], "="),
    ("1010", [(1, "1011"), (-1, "1012")], "="),
    ("1100", [(1, "1101"), (1, "1102"), (1, "1103"), (1, "1104")], "="),
    ("1165", [(1, "1166"), (1, "1167")], ">="),
)


def _d(value):
    return Decimal(str(value or 0))


def money(value):
    """«1 234,50»: two decimals, comma separator, space between thousands."""
    return f"{_d(value):,.2f}".replace(",", " ").replace(".", ",")


def _values(result):
    """({code: {column: Decimal}}, tolerance)."""
    if isinstance(result, dict):
        return {str(c): {k: _d(v) for k, v in cols.items()} for c, cols in result.items()}, EXACT_TOLERANCE
    values = {str(r["line_code"]): {k: _d(r.get(k)) for k in COLUMNS} for r in result}
    return values, Decimal(2)


def _column_date(column, filters):
    return getdate(filters["report_date"]) if column == "closing" else opening_date(filters["report_date"])


def _message(check, level, text, column=None):
    return {"check": check, "level": level, "message": text, "column": column}


def _balance_check(values, filters, tolerance):
    messages = []
    for column in COLUMNS:
        difference = values["1300"][column] - values["1900"][column]
        if abs(difference) > tolerance:
            day = formatdate(_column_date(column, filters), "dd.mm.yyyy")
            messages.append(_message("balance", ERROR, _(UNBALANCED).format(day, money(abs(difference))), column))
    return messages


def _sub_checks(values, filters, tolerance):
    messages = []
    for code, parts, relation in SUB_CHECKS:
        for column in COLUMNS:
            expected = sum((sign * values[part][column] for sign, part in parts), ZERO)
            difference = values[code][column] - expected
            broken = difference < -tolerance if relation == ">=" else abs(difference) > tolerance
            if broken:
                day = formatdate(_column_date(column, filters), "dd.mm.yyyy")
                formula = " ".join(("+" if sign > 0 else "−") + " " + part for sign, part in parts).lstrip("+ ")
                messages.append(
                    _message(f"sub_{code}", ERROR, _(SUB_CHECK).format(code, formula, day, money(abs(difference))), column)
                )
    return messages


def _f2_result(filters):
    from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
    from beeone_app.ledger.report.income_statement_f2.formulas import evaluate

    report_date = getdate(filters["report_date"])
    values = evaluate(F2_SECTION1_LINES, filters["organization"], getdate(f"{report_date.year}-01-01"), report_date)
    return _d(values["2350"]) - _d(values["2355"])


def _result_check(values, filters, tolerance):
    """Informational: the capital may change by other operations, so a difference is not an error."""
    change = values["1420"]["closing"] - values["1420"]["opening"]
    result = _f2_result(filters)
    if abs(change - result) > tolerance:
        return [_message("result_1420", INFO, _(RESULT_CHANGE).format(money(change), money(result)))]
    return []


def formula_accounts(lines=None):
    """Account prefixes used by the formulas of the form, with the accounts of the unclosed result (79, classes 7 and 9)."""
    prefixes = set()
    for line in lines or (F1_ASSET_LINES + F1_LIABILITY_LINES):
        for term in parse_formula(line[2]):
            if "account" in term:
                prefixes.add(term["account"])
            elif term.get("special"):
                prefixes.update(_RESULT_PREFIXES)
    return prefixes


def _is_covered(account, prefixes):
    if account.startswith(_RESULT_PREFIXES) and not account.startswith(_RESULT_EXCLUDED):
        return True
    return account.startswith(tuple(prefixes))


def _uncovered_accounts(filters, tolerance=EXACT_TOLERANCE):
    """Balance accounts with a non-zero balance on the column dates that are in no formula, in the order of the account code."""
    accounts = frappe.get_all("Ledger Account", filters={"off_balance": 0}, pluck="name")
    prefixes = formula_accounts()
    found = set()
    for column in ("closing", "opening"):
        sums = {}
        for row in entry_balances(filters["organization"], accounts, _column_date(column, filters)):
            sums[row["account"]] = sums.get(row["account"], ZERO) + _d(row["amount"])
        found.update(a for a, amount in sums.items() if abs(amount) > tolerance and not _is_covered(a, prefixes))
    return sorted(found)


def _coverage_check(filters):
    return [_message("coverage", WARNING, _(NOT_IN_BALANCE).format(account)) for account in _uncovered_accounts(filters)]


def run(result, filters):
    """All checks of the form for the result and the parameters; an empty list when everything is right."""
    values, tolerance = _values(result)
    return (
        _balance_check(values, filters, tolerance)
        + _sub_checks(values, filters, tolerance)
        + _result_check(values, filters, tolerance)
        + _coverage_check(filters)
    )


def render_message(messages):
    """HTML over the form: errors red, warnings orange, information grey."""
    colors = {ERROR: "red", WARNING: "darkorange", INFO: "gray"}
    return "".join(
        f'<div class="f1-check f1-check-{m["level"]}" style="color: {colors[m["level"]]}">{frappe.utils.escape_html(m["message"])}</div>'
        for m in messages
    )
