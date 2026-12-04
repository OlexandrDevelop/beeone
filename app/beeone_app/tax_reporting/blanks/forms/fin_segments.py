# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ф6 «Інформація за сегментами» on paper (no blank of 1С): the table of the form — the rows of the segment, every
segment in two columns «звітний рік — минулий рік», then «Усього» (columns 17, 18). The values of the year are the rows
of the report (forms/fin_segments.py, a row changed by hand wins), of the previous year counted again by the
generator for the segment of the same name. The XML (xml_forms/fin_segments.py) takes the table from here."""

from frappe.utils import add_years, flt

from beeone_app.tax_reporting.blanks.forms import _official_forms as of
from beeone_app.tax_reporting.blanks.forms import _staff_common as s
from beeone_app.tax_reporting.blanks.forms import fin_common as fc
from beeone_app.tax_reporting.forms import fin_segments as gen

# the rows of the form HiveFirm fills: (row, title, how it follows from the rows of the segment)
FORM_ROWS = [
    ("010", "Доходи від операційної діяльності звітних сегментів", ("011",)),
    ("011", "з них: доходи від реалізації продукції (товарів, робіт, послуг) зовнішнім покупцям", ("011",)),
    ("040", "Усього доходів звітних сегментів", ("011",)),
    ("070", "Усього доходів підприємства (р. 040 + р. 050 − р. 060)", ("011",)),
    ("080", "Витрати операційної діяльності", ("081",)),
    ("081", "з них: собівартість реалізованої продукції (товарів, робіт, послуг) зовнішнім покупцям", ("081",)),
    ("140", "Усього витрат звітних сегментів", ("081",)),
    ("170", "Усього витрат підприємства (р. 140 + р. 150 − р. 160)", ("081",)),
    ("180", "Фінансовий результат діяльності сегмента (р. 040 − р. 140)", ("180",)),
    ("190", "Фінансовий результат діяльності підприємства (р. 070 − р. 170)", ("180",)),
    ("200", "Активи звітних сегментів", ("200",)),
    ("230", "Усього активів підприємства", ("200",)),
]
FIRST_COLUMN, TOTAL_COLUMN = 3, 17


def _form_values(rows):
    """{form row: value} of one column from the rows 011, 081, 180, 200 of a segment."""
    return {code: sum(flt(rows.get(k)) for k in keys) for code, _title, keys in FORM_ROWS}


def segments(doc):
    """[(name, {form row: current}, {form row: previous})] of the segments of the report (thousands)."""
    by_number = {}
    for row in doc.get("rows") or []:
        code, _sep, number = (row.row_code or "").partition(".")
        if not number.isdigit():
            continue
        target = by_number.setdefault(int(number), {})
        if code == "S":
            target["name"] = (row.text_value or "").strip()
        else:
            target[code] = flt(row.value)
    start, end = fc.report_period(doc)
    previous = dict(gen.values(doc.organization, add_years(start, -1), add_years(end, -1)))
    out = []
    for number in sorted(by_number)[:gen.MAX_SEGMENTS]:
        data = by_number[number]
        name = data.get("name") or ""
        # the result is the difference of the form (р. 040 − р. 140), also after a row changed by hand
        rows = {**data, "180": flt(data.get("011")) - flt(data.get("081"))}
        out.append((name, _form_values(rows), _form_values(previous.get(name, {})) if name else {}))
    return out


def columns(doc):
    """{(form row, column): value} and {column: segment name} of the table of the form."""
    cells, names = {}, {}
    for n, (name, current, previous) in enumerate(segments(doc)):
        column = FIRST_COLUMN + 2 * n
        names[column] = names[column + 1] = name
        for code, _title, _keys in FORM_ROWS:
            for col, data in ((column, current), (column + 1, previous)):
                cells[(code, col)] = data.get(code, 0)
                total = (code, TOTAL_COLUMN + col - column)
                cells[total] = cells.get(total, 0) + data.get(code, 0)
    return cells, names


def pages(doc, head):
    info = s.org_info(doc.organization)
    cells, names = columns(doc)
    used = sorted({col for (_code, col) in cells if col < TOTAL_COLUMN})
    heads = "".join(f"<th>{s.e(names.get(col) or '—')}<br>{'звітний рік' if col % 2 else 'минулий рік'}</th>" for col in used)
    body = (of.page_head("Форма № 6", info.code)
            + f'<p class="c"><b>Інформація за сегментами</b><br>{s.e(fc.period_text(doc))}</p>'
            + f"<p>Підприємство: <b>{s.e(info.name)}</b>. Одиниця виміру: тис. грн</p>"
            + f"<table><tr><th>Найменування показника</th><th>Код рядка</th>{heads}"
            "<th>Усього<br>звітний рік</th><th>Усього<br>минулий рік</th></tr>")
    for code, title, _keys in FORM_ROWS:
        values = [cells.get((code, col), 0) for col in (*used, TOTAL_COLUMN, TOTAL_COLUMN + 1)]
        body += (f"<tr><td>{s.e(title)}</td><td>{code}</td>"
                 + "".join(f"<td>{s.e(fc.amount(v, 0) if v else '')}</td>" for v in values) + "</tr>")
    body += "</table>"
    body += (f'<table class="sign"><tr><td>Керівник</td><td>{s.e(head.get("HBOS") or "")}</td></tr>'
             f'<tr><td>Головний бухгалтер</td><td>{s.e(head.get("HBUH") or "")}</td></tr></table>')
    return [body]
