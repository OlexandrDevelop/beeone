# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Фінансова звітність» on the blanks of 1С by the form of the accounting policy on the report date:

- full (НП(С)БО 1): Ф1 «Баланс (Звіт про фінансовий стан)» (fin_f1, the start and the end of the period) and Ф2
  «Звіт про фінансові результати» (fin_f2, the period and the same period of the previous year), whole thousands;
- small (НП(С)БО 25): Ф1-м + Ф2-м on one sheet (fin_small), thousands with one decimal;
- micro: Ф1-мс + Ф2-мс (fin_micro), thousands with one decimal.

The amounts are counted from the ledger with the formulas of the balance (balance_sheet_f1) and of Ф2
(income_statement_f2) — the full form rounded as those reports round it (the totals from the rounded lines, the
rounding difference of the balance moved to 1190 / 1690); a line changed by hand in the report wins. Ф2-м folds the
lines of Ф2: 2120 інші операційні доходи, 2240 = 2200 + 2220 + 2240, 2180 = 2130 + 2150 + 2180, 2270 = 2250 + 2255 + 2270;
Ф2-мс: 2160 = all the other incomes, 2165 = all the other expenses.
"""

from decimal import Decimal

from frappe.utils import getdate

from beeone_app.tax_reporting.blanks import render
from beeone_app.tax_reporting.blanks.forms import fin_common as fc

BLANKS = {"full": ["fin_f1", "fin_f2"], "small": ["fin_small"], "micro": ["fin_micro"]}


def statement_form(doc):
    from beeone_app.ledger.policy import policy_on

    return (policy_on(doc.organization, doc.period_to) or {}).get("statement_form") or "full"


# ---------------------------------------------------------------- Ф1


def balance(doc, decimals):
    """{code: (opening, closing, brackets)} of the lines of the balance in the unit of the form."""
    from beeone_app.ledger.report.balance_sheet_f1 import rounding
    from beeone_app.ledger.report.balance_sheet_f1.balance_sheet_f1 import F1_LINES
    from beeone_app.ledger.report.balance_sheet_f1.formulas import evaluate_columns, parse_formula

    exact = evaluate_columns(F1_LINES, doc.organization, doc.period_to)
    if decimals == 0:
        columns = rounding.round_columns(F1_LINES, exact, rounding.THOUSAND_UAH)
    else:
        parsed = {str(line[0]): parse_formula(line[2]) for line in F1_LINES}
        columns = {}
        by_column = {}
        for column in ("opening", "closing"):
            rounded = {code: fc.thousands(exact[code][column], decimals) for code in parsed}
            values = rounding._compute(parsed, rounded, {})
            values = rounding.adjust_difference(parsed, rounded, values)
            by_column[column] = values
        columns = {code: {c: by_column[c][code] for c in by_column} for code in parsed}
    brackets = {str(line[0]): bool(line[4]) for line in F1_LINES}
    out = {code: [v["opening"], v["closing"], brackets.get(code)] for code, v in columns.items()}
    for code, (value, opening) in fc.manual_rows(doc, "Ф1").items():
        if code in out:
            out[code][1] = fc.dec(value)
            if opening is not None:
                out[code][0] = fc.dec(opening)
    return out


# ---------------------------------------------------------------- Ф2


def results_full(doc):
    """{code: (current, previous, brackets)} of the full Ф2 in whole thousands, as the report rounds it."""
    from beeone_app.ledger.report.income_statement_f2 import income_statement_f2 as f2
    from beeone_app.ledger.report.income_statement_f2.rounding import round_rows

    date = getdate(doc.period_to)
    rows = f2.section1_rows(doc.organization, date)
    by_code = {r["line_code"]: r for r in rows}
    more, _warn = f2.section2_3_rows(doc.organization, date, {c: r["current"] for c, r in by_code.items()},
                                     {c: r["previous"] for c, r in by_code.items()})
    rows = round_rows(rows + more, "тис. грн")
    out = {r["line_code"]: [fc.dec(r["current"]), fc.dec(r["previous"]), bool(r.get("brackets"))] for r in rows}
    for code, (value, _opening) in fc.manual_rows(doc, "Ф2").items():
        if code in out:
            out[code][0] = fc.dec(value)
    return out


def results_small(doc, micro, decimals):
    """{code: (current, previous, brackets)} of Ф2-м / Ф2-мс folded from the lines of section I of Ф2."""
    from beeone_app.ledger.report.income_statement_f2 import income_statement_f2 as f2

    rows = f2.section1_rows(doc.organization, getdate(doc.period_to))
    exact = {c: {r["line_code"]: r[c] for r in rows} for c in ("current", "previous")}
    out = {}
    for column, raw in exact.items():
        get = lambda *codes: sum((fc.dec(raw.get(c)) for c in codes), Decimal(0))  # noqa: E731
        k = lambda value: fc.thousands(value, decimals)  # noqa: E731
        v = {"2000": k(get("2000")), "2050": k(get("2050")), "2300": k(get("2300")), "2310": Decimal(0)}
        if micro:
            v["2160"] = k(get("2120", "2200", "2220", "2240"))
            v["2165"] = k(get("2130", "2150", "2180", "2250", "2255", "2270"))
            v["2280"] = v["2000"] + v["2160"]
            v["2285"] = v["2050"] + v["2165"]
        else:
            v["2120"] = k(get("2120"))
            v["2240"] = k(get("2200", "2220", "2240"))
            v["2180"] = k(get("2130", "2150", "2180"))
            v["2270"] = k(get("2250", "2255", "2270"))
            v["2280"] = v["2000"] + v["2120"] + v["2240"]
            v["2285"] = v["2050"] + v["2180"] + v["2270"]
        v["2290"] = v["2280"] - v["2285"]
        v["2350"] = v["2290"] - v["2300"] - v["2310"]
        for code, value in v.items():
            out.setdefault(code, [Decimal(0), Decimal(0), False])[0 if column == "current" else 1] = value
    expenses = {"2050", "2165", "2180", "2270", "2285", "2300", "2310"}
    for code in out:
        out[code][2] = code in expenses
    return out


# ---------------------------------------------------------------- the pages


def _put(values, sheet, prefix, code, column, value, decimals, brackets):
    name = fc.line_cell(sheet, prefix, code, column)
    if name:
        # a cell «_П…» is the bracketed one of the form; a negative result is in brackets as well
        values[name] = fc.amount(value, decimals, brackets=bool(brackets) and fc.dec(value) > 0)


def _balance_values(sheet, data, decimals):
    values = {}
    for code, (opening, closing, brackets) in data.items():
        _put(values, sheet, "П", code, 3, opening, decimals, brackets)
        _put(values, sheet, "П", code, 4, closing, decimals, brackets)
    return values


def _result_values(sheet, prefix, data, decimals):
    values = {}
    for code, (current, previous, brackets) in data.items():
        _put(values, sheet, prefix, code, 3, current, decimals, brackets)
        _put(values, sheet, prefix, code, 4, previous, decimals, brackets)
    return values


def pages(doc, head):
    form = statement_form(doc)
    blanks = [render.load(n) for n in BLANKS.get(form, BLANKS["full"])]
    if not all(b and b.get("sheets") for b in blanks):
        return []
    out = []
    if form == "full":
        f1 = fc.prepare(blanks[0]["sheets"][0])
        f2 = fc.prepare(blanks[1]["sheets"][0])
        values = {**fc.header(doc, head, f1, fc.average_headcount(doc)), **_balance_values(f1, balance(doc, 0), 0)}
        out.append((f1, values, {}))
        values = {**fc.header(doc, head, f2), **_result_values(f2, "П", results_full(doc), 0)}
        out.append((f2, values, {}))
        return out
    sheet = fc.prepare(blanks[0]["sheets"][0])
    decimals = fc.decimals_of(sheet)
    values = {**fc.header(doc, head, sheet, fc.average_headcount(doc)), **_balance_values(sheet, balance(doc, decimals), decimals),
              **_result_values(sheet, "ПП", results_small(doc, form == "micro", decimals), decimals)}
    out.append((sheet, values, {}))
    return out
