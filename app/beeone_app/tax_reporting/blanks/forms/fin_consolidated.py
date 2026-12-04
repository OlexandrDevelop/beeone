# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Консолідована фінзвітність (Ф1-к … Ф4-к) on paper: 1С has no blank of it, so every form is a table drawn here —
Ф1-к «код рядка — показник — на початок — на кінець», Ф2-к and Ф3-к «за звітний період — за аналогічний період
попереднього року», Ф4-к the columns of the equity. The titles of the lines are those of Ф1 and Ф2 (balance_sheet_f1,
income_statement_f2); the values are the ones of the generator (forms/fin_consolidated.py), a line changed by hand in
the report wins. The XML (xml_forms/fin_consolidated.py) takes the values from here."""

from beeone_app.tax_reporting.blanks.forms import _official_forms as of
from beeone_app.tax_reporting.blanks.forms import _staff_common as s
from beeone_app.tax_reporting.blanks.forms import fin_common as fc
from beeone_app.tax_reporting.forms import cash_flow, equity
from beeone_app.tax_reporting.forms import fin_consolidated as fk

# the columns of Ф4-к: 3–9 the kinds of the equity, 10 «належить власникам материнської компанії», 11 the
# non-controlling share (not counted), 12 «разом»
EQUITY_COLUMNS = {"registered": 3, "revaluation": 4, "additional": 5, "reserve": 6, "retained": 7, "unpaid": 8,
                  "withdrawn": 9, "total": 10}
TOTAL_COLUMN = 12


def _manual(doc, section, data, column):
    for code, (value, opening) in fc.manual_rows(doc, section).items():
        if code in data:
            data[code][column] = fc.dec(value)
            if opening is not None and column == 1:
                data[code][0] = fc.dec(opening)
    return data


def balance(doc):
    """{code: [opening, closing]} of Ф1-к in whole thousands."""
    values, _excluded = fk.balance(doc.organization, doc.period_to)
    return _manual(doc, fk.F1K, {code: [v["opening"], v["closing"]] for code, v in values.items()}, 1)


def results(doc):
    """{code: [current, previous]} of Ф2-к in whole thousands."""
    values, _sales = fk.results(doc.organization, doc.period_to)
    return _manual(doc, fk.F2K, {code: [v["current"], v["previous"]] for code, v in values.items()}, 0)


def cash_flows(doc):
    """{code: [current, previous]} of Ф3-к in whole thousands."""
    start, end = fc.report_period(doc)
    current = fk.cash_flows(doc.organization, start, end)
    previous = fk.cash_flows(doc.organization, *fk.previous_year(start, end))
    data = {code: [fc.dec(current.get(code)), fc.dec(previous.get(code))] for _s, code, _t in cash_flow.LINES}
    return _manual(doc, fk.F3K, data, 0)


def equity_matrix(doc):
    """{row: {column key: thousands}} of Ф4-к; a total changed by hand wins."""
    start, end = fc.report_period(doc)
    rows = fk.equity_matrix(doc.organization, start, end)
    for code, (value, _opening) in fc.manual_rows(doc, fk.F4K).items():
        if code in rows:
            rows[code]["total"] = value
    return rows


def _amount(value):
    value = fc.dec(value)
    return fc.amount(value, 0) if value else ""


def _table(title, heads, rows):
    head = "".join(f"<th>{s.e(h)}</th>" for h in heads)
    body = "".join("<tr>" + "".join(f"<td>{s.e(cell)}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<h2>{s.e(title)}</h2><table><tr>{head}</tr>{body}</table>"


def _head(doc, head, form, title, when):
    info = s.org_info(doc.organization)
    members = fk.group(doc.organization)
    return (of.page_head(form, info.code)
            + f'<p class="c"><b>{s.e(title)}</b><br>{s.e(when)}</p>'
            + f"<p>Материнська організація: <b>{s.e(info.name)}</b>. Організацій у групі: {len(members)}. "
            "Одиниця виміру: тис. грн</p>")


def _signature(head):
    return (f'<table class="sign"><tr><td>Керівник</td><td>{s.e(head.get("HBOS") or "")}</td></tr>'
            f'<tr><td>Головний бухгалтер</td><td>{s.e(head.get("HBUH") or "")}</td></tr></table>')


def pages(doc, head):
    from beeone_app.ledger.report.balance_sheet_f1.balance_sheet_f1 import F1_LINES

    f1 = balance(doc)
    rows = [(str(line[0]), line[1], _amount(f1[str(line[0])][0]), _amount(f1[str(line[0])][1])) for line in F1_LINES]
    page1 = (_head(doc, head, "Форма № 1-к", "Консолідований баланс (Звіт про фінансовий стан)",
                   fc.balance_date_text(doc))
             + _table("Ф1-к", ("Код рядка", "Показник", "На початок звітного періоду", "На кінець звітного періоду"), rows)
             + _signature(head))
    f2 = results(doc)
    titles = fk.result_titles()
    rows = [(code, title, _amount(f2[code][0]), _amount(f2[code][1])) for code, title in titles.items() if code in f2]
    page2 = (_head(doc, head, "Форма № 2-к",
                   "Консолідований звіт про фінансові результати (Звіт про сукупний дохід)", fc.period_text(doc))
             + _table("Ф2-к", ("Код рядка", "Показник", "За звітний період", "За аналогічний період попереднього року"),
                      rows)
             + _signature(head))
    f3 = cash_flows(doc)
    rows = [(code, title, _amount(f3[code][0]), _amount(f3[code][1])) for _s, code, title in cash_flow.LINES]
    page3 = (_head(doc, head, "Форма № 3-к", "Консолідований звіт про рух грошових коштів",
                   fc.period_text(doc))
             + _table("Ф3-к", ("Код рядка", "Показник", "За звітний період", "За аналогічний період попереднього року"),
                      rows)
             + _signature(head))
    f4 = equity_matrix(doc)
    titles4 = [t for _k, _a, t in equity.COLUMNS_EQ]
    rows = [(code, title, *(_amount(f4[code].get(key)) for key, _a, _t in equity.COLUMNS_EQ), _amount(f4[code]["total"]),
             "", _amount(f4[code]["total"])) for code, title in equity.ROWS]
    page4 = (_head(doc, head, "Форма № 4-к", "Консолідований звіт про власний капітал",
                   fc.period_text(doc))
             + _table("Ф4-к", ("Код рядка", "Стаття", *titles4, "Належить власникам материнської компанії",
                               "Неконтрольована частка", "Разом"), rows)
             + _signature(head))
    return [page1, page2, page3, page4]
