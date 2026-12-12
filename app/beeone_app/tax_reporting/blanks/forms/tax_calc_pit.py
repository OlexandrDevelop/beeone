# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Податковий розрахунок сум доходу, нарахованого (сплаченого) на користь платників податків — фізичних осіб, і сум
утриманого з них податку, а також сум нарахованого єдиного внеску — on its blank (form of наказ МФУ від 13.01.2015 № 4
у редакції наказу № 773 від 15.12.2020; J0500110, Д1 J0510110, 4ДФ J0510410).

The 1С of the user has no full blank of the form (it was filled in «FREDO Звіт»): the pages are drawn here — the title
page (01 тип, 02 період, 03 платник, 031 податковий номер, 04 адреса, 05 орган ДПС, 06 додатки, 07 КВЕД, 09 ознака,
10–110 чисельність, розділ I нарахування доходу та ЄСВ, розділи II–III, підписи), Додаток 1 (Д1, таблиця 1 by
застрахована особа and month) and Додаток 4 (4ДФ, розділ I by фізична особа and ознака доходу, розділи II–III). The
texts of the lines and of the columns are those of the official form (the lines of the title page — from the sheet of
1С, blanks/tax_calc_pit.json). The kinds `tax_calc_pit` (4ДФ) and `ssc_report` (Д1) are two parts of one Розрахунок:
both print it whole, the other part is counted for the same quarter by the generator of the report.
"""

import json
import math
import re

import frappe
from frappe.utils import add_days, add_months, escape_html, flt, formatdate, getdate

from beeone_app.tax_reporting.blanks import render
from beeone_app.tax_reporting.blanks.values import money

APPROVED = ("ЗАТВЕРДЖЕНО<br>Наказ Міністерства фінансів України<br>13.01.2015 № 4<br>"
            "(у редакції наказу Міністерства фінансів України<br>15 грудня 2020 року № 773)")
TITLE = ("ПОДАТКОВИЙ РОЗРАХУНОК<br><span style='font-weight:400'>сум доходу, нарахованого (сплаченого) на користь "
         "платників податків — фізичних осіб, і сум утриманого з них податку, а також сум нарахованого єдиного внеску</span>")
TYPES = (("011", "Звітний", "original"), ("012", "Звітний новий", "new_original"), ("013", "Уточнюючий", "correcting"),
         ("014", "Довідковий", "reference"))
ROWS_PER_PAGE = 20  # the rows of a page of an appendix (the count of the sheets in line 06)

CSS = """
.tc{font-family:Arial,"Helvetica Neue",sans-serif;color:#000;background:#fff;font-size:8pt;width:700px}
.tc table{border-collapse:collapse;width:100%;table-layout:auto;margin:0 0 6px;font-size:8pt}
.tc td,.tc th{border:1px solid #000;padding:2px 3px;vertical-align:middle;line-height:1.2;word-wrap:break-word}
.tc th{font-weight:400;text-align:center;font-size:7pt}
.tc td.code{width:34px}
.tc .nb td,.tc td.nb{border:0}
.tc .c{text-align:center}.tc .r{text-align:right;white-space:nowrap}.tc .b{font-weight:700}
.tc .code{text-align:center;width:34px}
.tc .box{display:inline-block;min-width:14px;height:14px;border:1px solid #000;text-align:center;line-height:14px;
 margin:0 1px;padding:0 2px;font-weight:700}
.tc .title{text-align:center;font-weight:700;font-size:10pt;margin:6px 0 8px}
.tc .approved{margin-left:auto;width:270px;font-size:7.5pt;margin-bottom:4px}
.tc .stamp{border:1px solid #000;width:230px;height:62px;font-size:7pt;text-align:center;padding-top:4px;float:left}
.tc .head{overflow:hidden;margin-bottom:6px}
.tc .sec{font-weight:700;text-align:center;margin:8px 0 3px}
.tc .note{font-size:6.5pt}
.tc .sign td{border:0;padding:4px 3px}
.tc .line{border-bottom:1px solid #000;display:inline-block;min-width:150px}
.tc .small{font-size:6.5pt;text-align:center}
"""


def _e(value):
    return escape_html("" if value is None else str(value))


def _n(value):
    """A whole number of the lines of the persons (blank for zero)."""
    value = flt(value)
    return "" if not value else str(int(value)) if value == int(value) else money(value)


# ---------------------------------------------------------------- the data of the quarter


def _is_monthly(doc):
    if doc.get("periodicity") == "month":
        return True
    if doc.get("periodicity") == "quarter":
        return False
    if doc.get("period_from") and doc.get("period_to"):
        return (getdate(doc.period_to) - getdate(doc.period_from)).days < 35
    return False


def _quarter(doc):
    if _is_monthly(doc):
        if doc.get("period_from"):
            start = getdate(doc.period_from).replace(day=1)
        else:
            year = int(doc.year or getdate(doc.period_to).year)
            number = int(doc.period_number or getdate(doc.period_to).month)
            start = getdate(f"{year}-{number:02d}-01")
        end = getdate(add_days(add_months(start, 1), -1))
        return start.year, start.month, start, end, [start]
    year = int(doc.year or getdate(doc.period_to).year)
    number = int(doc.period_number or (getdate(doc.period_to).month - 1) // 3 + 1)
    start = getdate(f"{year}-{3 * number - 2:02d}-01")
    end = add_days(add_months(start, 3), -1)
    months = [add_months(start, k) for k in range(3)]
    return year, number, start, getdate(end), months


def _appendix(doc, code):
    rows = [json.loads(r.data or "{}") for r in doc.get("appendix_rows") or [] if r.appendix_code == code]
    return rows


def ssc_rows(doc):
    """The rows of Д1: the stored rows of a `ssc_report`, else the ones the generator counts for the quarter."""
    if doc.report_kind == "ssc_report":
        rows = _appendix(doc, "ЄСВ")
        if rows:
            return rows
    from beeone_app.tax_reporting.report.unified_tax_calculation import unified_tax_calculation as utc

    _y, _n_, start, end, _m = _quarter(doc)
    return utc.salary_rows(doc.organization, start, end, "ssc_report")


def pit_rows(doc):
    """The rows of 4ДФ: the stored rows of a `tax_calc_pit`, else the ones the generator counts for the quarter."""
    if doc.report_kind == "tax_calc_pit":
        rows = _appendix(doc, "4ДФ")
        if rows:
            return rows
    from beeone_app.tax_reporting.report.unified_tax_calculation import appendix_4df
    from beeone_app.tax_reporting.report.unified_tax_calculation import unified_tax_calculation as utc

    _y, _n_, start, end, _m = _quarter(doc)
    return utc.salary_rows(doc.organization, start, end, "tax_calc_pit") + appendix_4df.dividend_rows(doc.organization, start, end)


def _accrued_by_month(organization, start, end):
    """{«YYYY-MM»: the whole income accrued to the employees in the month} (the accruals of the payroll)."""
    from beeone_app.tax_reporting.report.unified_tax_calculation import unified_tax_calculation as utc

    out = {}
    for table, row in utc._payroll_lines(organization, start, end):
        if table == "accruals":
            key = str(row.pay_period)[:7]
            out[key] = out.get(key, 0) + flt(row.amount)
    return out


def _gender(tin):
    if not tin:
        return ""
    return frappe.db.get_value("Individual", {"tax_id": tin}, "gender") or ""


def _employments(organization):
    """[(hire, dismissal)] of the staff employees (main place of work) of the organization; a card without the dates (the
    employees loaded from 1С) takes them from the orders «Прийом, переведення, звільнення»."""
    from beeone_app.tax_reporting.report.unified_tax_calculation.appendix_4df import order_dates

    out = []
    for e in frappe.get_all("Employee", filters={"organization": organization},
                            fields=["name", "hire_date", "dismissal_date", "employment_type"]):
        if e.employment_type not in (None, "", "main"):
            continue
        orders = order_dates(e.name)
        hired = e.hire_date or orders.get("hire")
        if hired:
            out.append((getdate(hired), getdate(e.dismissal_date or orders.get("dismissal")) if (e.dismissal_date or orders.get("dismissal")) else None))
    return out


def _staff(organization, month):
    """(штатна чисельність on the end of the month, середньооблікова кількість, облікова on the end of the month)."""
    end = add_days(add_months(month, 1), -1)
    jobs = _employments(organization)
    on_end = sum(1 for hired, gone in jobs if hired <= end and (not gone or gone >= end))
    days = (end - month).days + 1
    person_days = sum(max(0, ((min(end, gone) if gone else end) - max(month, hired)).days + 1) for hired, gone in jobs)
    return on_end, round(person_days / days) if days else 0, on_end


def title_values(doc):
    """{line: [month 1, month 2, month 3] or value} of the title page."""
    _year, _number, start, end, months = _quarter(doc)
    keys = [m.strftime("%Y-%m") for m in months]
    ssc = ssc_rows(doc)
    accrued = _accrued_by_month(doc.organization, start, end)
    v = {}
    staff = [_staff(doc.organization, m) for m in months]
    v["10"] = [s[0] for s in staff]
    v["101"] = [s[1] for s in staff]
    v["104"] = [s[2] for s in staff]
    persons = [{r.get("tin") or r.get("full_name") for r in ssc if r.get("earning_type") == k} for k in keys]
    v["105"] = [len(p) for p in persons]
    v["108"] = [sum(1 for t in p if _gender(t) == "female") for p in persons]
    v["109"] = [sum(1 for t in p if _gender(t) == "male") for p in persons]
    base = [sum(flt(r.get("ssc_base")) for r in ssc if r.get("earning_type") == k) for k in keys]
    paid = [sum(flt(r.get("ssc_accrued")) for r in ssc if r.get("earning_type") == k) for k in keys]
    income = [flt(accrued.get(k)) or base[n] for n, k in enumerate(keys)]
    v["1"] = v["1.1"] = income
    v["2"] = v["2.1"] = base
    v["3"] = v["3.1"] = paid
    v["7"] = paid
    v["8"] = sum(paid)
    return v


# ---------------------------------------------------------------- the pieces of the pages


def _head(doc, head, kind_title, approved=APPROVED, stamp=True):
    return (f'<div class="head">{"<div class=stamp>Відмітка про одержання<br>(штамп контролюючого органу,<br>дата, вхідний №)</div>" if stamp else ""}'
            f'<div class="approved">{approved}</div></div><div class="title">{kind_title}</div>')


def _type_row(doc):
    kind = doc.get("report_type") or "original"
    boxes = "".join(f'<td class="code">{code}</td><td>{name}</td><td class="c" style="width:22px">'
                    f'{"X" if value == kind else ""}</td>' for code, name, value in TYPES)
    return f'<table><tr><td class="code b">01</td>{boxes}</tr></table>'


def _period_row(doc, extra=""):
    from beeone_app.tax_reporting.blanks.forms._html_forms import MONTHS

    year, number, _s, _e_, months = _quarter(doc)
    digits = "".join(f'<span class="box">{ch}</span>' for ch in str(year))
    if len(months) == 1:
        label = f'<span class="box">{number}</span> <span class="small">(місяць — {_e(MONTHS[number - 1])} {year})</span>'
    else:
        label = f'<span class="box">{number}</span> <span class="small">(квартал)</span>'
    return ('<table><tr><td class="code b">02</td><td style="width:170px">Звітний (податковий) період</td>'
            f'<td>{digits} <span class="small">(рік)</span> &nbsp; {label}{extra}</td></tr></table>')


def _payer_rows(doc, head, with_address=True):
    rows = [f'<tr><td class="code b">03</td><td colspan="3"><span class="small">Повне найменування юридичної особи / '
            f'прізвище, імʼя, по батькові (за наявності) фізичної особи</span><br><b>{_e(head.get("HNAME"))}</b></td></tr>',
            f'<tr><td class="code b">031</td><td colspan="3">Податковий номер платника податку або серія (за наявності) '
            f'та номер паспорта: <b>{_e(head.get("HTIN"))}</b></td></tr>']
    if with_address:
        address = head.get("HLOC") or ""
        postcode = (re.search(r"\b\d{5}\b", address) or [""])[0]
        rows.append('<tr><td class="code b">032</td><td colspan="3">Код за КАТОТТГ за місцезнаходженням / '
                    'відокремлений підрозділ: </td></tr>')
        rows.append(f'<tr><td class="code b">04</td><td>Податкова адреса платника податку<br><b>{_e(address)}</b></td>'
                    f'<td style="width:160px">Поштовий індекс <b>{_e(postcode)}</b><br>Телефон <b>{_e(head.get("HTEL"))}</b></td>'
                    f'<td style="width:150px">Електронна адреса<br><b>{_e(head.get("HEMAIL"))}</b></td></tr>')
        rows.append(f'<tr><td class="code b">05</td><td colspan="3">Найменування контролюючого органу, до якого подається '
                    f'Розрахунок: <b>{_e(doc.get("tax_office_code"))}</b></td></tr>')
    return "<table>" + "".join(rows) + "</table>"


def _sign(doc, head, when=None):
    filled = formatdate(getdate(doc.get("filed_on") or doc.get("posting_date") or getdate()), "dd.MM.yyyy")
    return (f'<table class="sign"><tr><td style="width:150px">Дата подання</td><td><span class="line">{filled}</span></td></tr>'
            '<tr><td>Керівник (уповноважена особа) / фізична особа (законний представник)</td>'
            f'<td><span class="line">{_e(head.get("HKBOS"))}</span> <span class="line" style="min-width:90px"></span> '
            f'<span class="line">{_e(head.get("HBOS"))}</span><div class="small">(реєстраційний номер облікової картки '
            'платника податків / серія та номер паспорта) &nbsp; (підпис) &nbsp; (власне імʼя, прізвище)</div></td></tr>'
            '<tr><td>Головний бухгалтер (особа, відповідальна за ведення бухгалтерського обліку)</td>'
            f'<td><span class="line">{_e(head.get("HKBUH"))}</span> <span class="line" style="min-width:90px"></span> '
            f'<span class="line">{_e(head.get("HBUH"))}</span><div class="small">(реєстраційний номер облікової картки '
            'платника податків / серія та номер паспорта) &nbsp; (підпис) &nbsp; (власне імʼя, прізвище)</div></td></tr>'
            '<tr><td colspan="2" class="note">М. П. (за наявності)</td></tr></table>')


def _sheet_texts():
    """{line code: the text of the line} of the title page from the sheet of 1С (the official wording; the misprints of
    the sheet — «2.2.» for 2.1, «редньооблікова» — corrected)."""
    sheet = render.load("tax_calc_pit")["sheets"][0]
    out = {}
    for r in sorted(sheet["rows"]):
        cells = sheet["rows"][r]["cells"]
        code = (cells.get(0) or ["", 0])[0].strip()
        text = " ".join((cells.get(2) or ["", 0])[0].split())
        if code == "2.2.":
            code = "2.1"
        if code and text and code not in out:
            out[code] = text
    if out.get("101", "").startswith("редньо"):
        out["101"] = "Се" + out["101"]
    return out


STAFF_LINES = ["10", "101", "102", "103", "104", "105", "106", "108", "109", "110"]
SECTION1 = ["1", "1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.6.3", "2", "2.1", "2.2", "2.3", "2.4", "2.5", "2.6", "2.6.3",
            "3", "3.1", "3.2", "3.2.1", "3.3", "3.3.1", "3.4", "3.4.1", "3.5", "3.7", "3.7.3", "4", "4.1", "4.1.1",
            "4.1.2", "4.1.3", "4.2", "4.3", "4.4", "4.4.3", "6", "6.1", "6.1.1", "6.1.2", "6.1.3", "6.2", "6.3", "6.4",
            "6.4.3", "7", "8"]
# the sections II and III of the form (the lines of the Порядок, розділ III п. 3, 4); filled when the payer has them
SECTION2 = [("1", "Загальна сума грошового забезпечення військовослужбовців, поліцейських, осіб рядового і начальницького складу"),
            ("2", "Загальна сума грошового забезпечення, на яку нараховується єдиний внесок (у межах максимальної величини)"),
            ("2.1", "сума грошового забезпечення, на яку нараховується єдиний внесок"),
            ("2.2", "різниця між розміром мінімальної заробітної плати та фактично нарахованим грошовим забезпеченням"),
            ("3", "Загальна сума допомоги у звʼязку з вагітністю та пологами, на яку нараховується єдиний внесок"),
            ("4", "Загальна сума допомоги у звʼязку з вагітністю та пологами в межах максимальної величини"),
            ("4.1", "сума допомоги, на яку нараховується єдиний внесок"),
            ("4.2", "різниця між розміром мінімальної заробітної плати та фактично нарахованою сумою допомоги"),
            ("5", "Нараховано єдиного внеску на суми грошового забезпечення (5.1 + 5.2)"), ("5.1", "за ставкою 22,0 %"),
            ("5.2", "на суми різниці до мінімальної заробітної плати (22 %)"),
            ("6", "Донараховано єдиного внеску (6.1 + 6.2)"), ("6.1", "донараховано єдиного внеску"),
            ("6.2", "додатково утримано єдиного внеску"), ("7", "Пеня (0,1 %)"), ("7.1", "пеня на суми донарахованого єдиного внеску"),
            ("8", "Зменшено суму єдиного внеску (8.1 + 8.2)"), ("8.1", "зменшено суму нарахувань єдиного внеску"),
            ("8.2", "зменшено суму утримань єдиного внеску"),
            ("9", "Нараховано єдиного внеску на суми допомоги у звʼязку з вагітністю та пологами (9.1 + 9.2)"),
            ("9.1", "за ставкою 22,0 %"), ("9.2", "на суми різниці до мінімальної заробітної плати (22,0 %)"),
            ("10", "Донараховано єдиного внеску на суми допомоги (10.1 + 10.2)"), ("10.1", "донараховано єдиного внеску"),
            ("10.2", "додатково утримано єдиного внеску"), ("11", "Пеня (0,1 %)"), ("11.1", "пеня на суми донарахованого єдиного внеску"),
            ("12", "Зменшено суму єдиного внеску на суми допомоги (12.1 + 12.2)"), ("12.1", "зменшено суму нарахувань"),
            ("12.2", "зменшено суму утримань"),
            ("13", "Загальна сума єдиного внеску із сум грошового забезпечення, що підлягає сплаті"),
            ("14", "Сума єдиного внеску із сум грошового забезпечення, що підлягає сплаті за звітний квартал"),
            ("15", "Загальна сума єдиного внеску із сум допомоги у звʼязку з вагітністю та пологами, що підлягає сплаті"),
            ("16", "Сума єдиного внеску із сум допомоги, що підлягає сплаті за звітний квартал")]
SECTION3 = [("1", "Нарахована сума грошового забезпечення батькам-вихователям, прийомним батькам, патронатним вихователям"),
            ("2", "Сума нарахованого єдиного внеску на суми грошового забезпечення"),
            ("3", "Сума донарахованого єдиного внеску"), ("4", "Сума, на яку зменшено суму єдиного внеску"),
            ("5", "Пеня (0,1 %)"), ("5.1", "пеня на суми донарахованого єдиного внеску"),
            ("6", "Сума єдиного внеску, що підлягає сплаті"), ("7", "Сума єдиного внеску, що підлягає сплаті за звітний квартал")]


def _month_table(title, lines, texts, values, months, money_values=True, unit="(грн коп.)"):
    head = "".join(f'<th style="width:78px">{k + 1}<br><span class="note">{formatdate(m, "MMMM yyyy")}</span></th>'
                   for k, m in enumerate(months))
    out = [f'<div class="sec">{title}</div><div class="r note">{unit}</div><table><tr><th class="code">Код рядка</th>'
           f'<th>Найменування показника</th>{head}</tr>']
    for code in lines:
        text = texts.get(code, "") if isinstance(texts, dict) else dict(texts).get(code, "")
        value = values.get(code)
        fmt = money if money_values else _n
        if isinstance(value, list):
            cells = "".join(f'<td class="r">{fmt(x)}</td>' for x in value)
        elif value is not None:  # a period total: under the first month, the others crossed out
            cells = f'<td class="r">{fmt(value)}</td>' + '<td class="c">Х</td>' * (len(months) - 1)
        else:
            cells = "<td></td>" * len(months)
        bold = " b" if "." not in code and code not in ("102", "103", "108", "109") else ""
        out.append(f'<tr><td class="code{bold}">{code}</td><td class="{bold.strip()}">{_e(text)}</td>{cells}</tr>')
    out.append("</table>")
    return "".join(out)


# ---------------------------------------------------------------- the pages


def title_page(doc, head, ssc, pit):
    _year, _number, _start, _end, months = _quarter(doc)
    texts = _sheet_texts()
    values = title_values(doc)
    sheets = lambda rows: max(1, math.ceil(len(rows) / ROWS_PER_PAGE)) if rows else 0  # noqa: E731
    appendices = [("Д1", "Додаток 1 «Відомості про нарахування заробітної плати (доходу, грошового забезпечення) "
                         "застрахованим особам»", ssc), ("Д4", "Додаток 4 (4ДФ) «Відомості про суми нарахованого доходу, "
                         "утриманого та сплаченого податку на доходи фізичних осіб та військового збору»", pit),
                  ("Д5", "Додаток 5 «Відомості про трудові відносини осіб та період проходження військової служби»", []),
                  ("Д6", "Додаток 6 «Відомості про наявність підстав для обліку стажу окремим категоріям осіб»", [])]
    app = "".join(f'<tr><td class="code">{code}</td><td>{text}</td><td class="c">{1 if rows else "—"}</td>'
                  f'<td class="c">{sheets(rows) or "—"}</td></tr>' for code, text, rows in appendices)
    kved = head.get("ОргВЭД") or ""
    return "".join([
        f"<style>{CSS}</style><div class='tc'>",
        _head(doc, head, TITLE),
        _type_row(doc), _period_row(doc), _payer_rows(doc, head),
        '<table><tr><td class="code b">06</td><td colspan="3"><b>Інформація про додатки, що додаються до Розрахунку</b></td></tr>'
        '<tr><th class="code"></th><th>Додаток</th><th style="width:70px">кількість додатків</th>'
        f'<th style="width:70px">кількість аркушів</th></tr>{app}</table>',
        f'<table><tr><td class="code b">07</td><td>Код основного виду економічної діяльності (КВЕД)</td>'
        f'<td style="width:150px" class="c b">{_e(kved)}</td></tr>'
        '<tr><td class="code b">08</td><td>Клас професійного ризику виробництва</td><td></td></tr>'
        '<tr><td class="code b">09</td><td>Ознака платника: 091 — роботодавець</td><td class="c b">X</td></tr></table>',
        _month_table("Чисельність працівників", STAFF_LINES, texts, values, months, money_values=False, unit="(осіб)"),
        _month_table("Розділ I. Нарахування доходу та єдиного внеску за найманих працівників у розрізі місяців звітного кварталу",
                     SECTION1, texts, values, months),
        _month_table("Розділ II. Нарахування грошового забезпечення та єдиного внеску за військовослужбовців, поліцейських, "
                     "осіб рядового і начальницького складу та на суми допомоги у звʼязку з вагітністю та пологами",
                     [c for c, _t in SECTION2], SECTION2, {}, months),
        _month_table("Розділ III. Нарахування грошового забезпечення та єдиного внеску за патронатних вихователів, "
                     "батьків-вихователів та прийомних батьків", [c for c, _t in SECTION3], SECTION3, {}, months),
        _sign(doc, head), "</div>"])


D1_COLUMNS = [("4", "N з/п", 22), ("5", "Громадянин України (1 — так, 0 — ні)", 30), ("6", "Чоловік — Ч, жінка — Ж", 26),
              ("7", "Реєстраційний номер облікової картки платника податків або серія (за наявності) та номер паспорта", 74),
              ("8", "Код категорії ЗО", 30), ("9", "Тип нарахувань", 30),
              ("10", "Місяць та рік, за який проведено нарахування", 46), ("11", "Прізвище, імʼя, по батькові ЗО", 110),
              ("12", "Кількість календарних днів тимчасової непрацездатності", 34),
              ("13", "Кількість календарних днів без збереження заробітної плати", 34),
              ("14", "Кількість днів перебування у трудових / ЦП відносинах протягом календарного звітного місяця", 36),
              ("15", "Кількість календарних днів відпустки у звʼязку з вагітністю та пологами", 34),
              ("16", "Загальна сума нарахованої заробітної плати / доходу (усього з початку звітного місяця)", 58),
              ("17", "Сума нарахованої заробітної плати / доходу у межах максимальної величини, на яку нараховується єдиний внесок", 58),
              ("18", "Сума різниці між розміром мінімальної заробітної плати та фактично нарахованою заробітною платою", 50),
              ("19", "Сума утриманого єдиного внеску за звітний місяць", 46),
              ("20", "Сума нарахованого єдиного внеску за звітний місяць", 50),
              ("21", "Ознака наявності трудової книжки (1 — так, 0 — ні)", 28), ("22", "Ознака наявності спецстажу (1 — так, 0 — ні)", 28),
              ("23", "Ознака неповного робочого часу (1 — так, 0 — ні)", 28), ("24", "Ознака нового робочого місця (1 — так, 0 — ні)", 28),
              ("25", "Ознака (0, 1)", 24)]


def _month_days(key, tin=None, organization=None):
    """Column 14: the days of the month the person was employed (hired / dismissed within the month count from / to
    that day)."""
    first = getdate(f"{key}-01")
    last = add_days(add_months(first, 1), -1)
    individual = frappe.db.get_value("Individual", {"tax_id": tin}, "name") if tin else None
    if not (individual and organization):
        return (last - first).days + 1
    days = set()
    from beeone_app.tax_reporting.report.unified_tax_calculation.appendix_4df import order_dates

    for e in frappe.get_all("Employee", filters={"individual": individual, "organization": organization},
                            fields=["name", "hire_date", "dismissal_date"]):
        orders = order_dates(e.name)
        hired, dismissed = e.hire_date or orders.get("hire"), e.dismissal_date or orders.get("dismissal")
        start = max(first, getdate(hired)) if hired else first
        end = min(last, getdate(dismissed)) if dismissed else last
        for k in range((end - start).days + 1):
            days.add(add_days(start, k))
    return len(days) or (last - first).days + 1


def d1_page(doc, head, ssc):
    year, number, _s, _e_, months = _quarter(doc)
    header = "".join(f'<th style="width:{w}px">{n}. {t}</th>' for n, t, w in D1_COLUMNS)
    rows = []
    totals = [0.0, 0.0, 0.0, 0.0]
    flagged = doc.get("report_type") in ("new_original", "correcting")
    with_days = {r.get("tin") for r in ssc if "days_employed" in r}
    for n, r in enumerate(ssc, 1):
        key = r.get("accrual_month") or r.get("earning_type") or ""
        gender = {"female": "Ж", "male": "Ч"}.get(_gender(r.get("tin")), "")
        base, accrued = flt(r.get("ssc_base")), flt(r.get("ssc_accrued"))
        income = flt(r.get("income")[0]) if isinstance(r.get("income"), list) and r.get("income")[0] else base
        if "accrued" in r:
            income = flt(r.get("accrued"))
        withheld, diff = flt(r.get("ssc_withheld")), flt(r.get("min_wage_diff"))
        removed = r.get("row_flag") in (1, "1", True)
        if not removed:
            totals = [totals[0] + income, totals[1] + base, totals[2] + withheld, totals[3] + accrued]
        month = f"{key[5:7]}.{key[:4]}" if len(key) == 7 else ""
        days = r.get("days_employed")
        if days is None and r.get("tin") not in with_days and month and not r.get("accrual_type"):
            days = _month_days(key, r.get("tin"), doc.organization)
        kind = r.get("employment_type")
        cells = [str(n), "1", gender, r.get("tin") or "", r.get("ssc_category") or "1", r.get("accrual_type") or "", month,
                 r.get("full_name") or "", r.get("days_disability") or "", r.get("days_unpaid") or "", days or "",
                 r.get("days_maternity") or "", money(income), money(base), money(diff) if diff else "", money(withheld),
                 money(accrued), "1" if kind in (None, "", "main") else "0", "1" if kind == "part_time" else "0", "0", "0",
                 ("1" if removed else "0") if flagged else ""]
        rows.append("<tr>" + "".join(f'<td class="{"r" if k in (12, 13, 14, 15, 16) else "c" if k != 7 else ""}">{_e(c)}</td>'
                                     for k, c in enumerate(cells)) + "</tr>")
    rows.append('<tr><td colspan="12" class="r b">Усього:</td>' + "".join(
        f'<td class="r b">{money(x)}</td>' for x in totals[:2]) + '<td></td>' + "".join(
        f'<td class="r b">{money(x)}</td>' for x in totals[2:]) + '<td colspan="5"></td></tr>')
    return "".join([
        f"<style>{CSS}</style><div class='tc' style='width:980px'>",
        _head(doc, head, "Додаток 1<br><span style='font-weight:400'>до Податкового розрахунку сум доходу, нарахованого "
                         "(сплаченого) на користь платників податків — фізичних осіб, і сум утриманого з них податку, а також "
                         "сум нарахованого єдиного внеску</span>", approved="", stamp=False),
        _type_row(doc), _period_row(doc), _payer_rows(doc, head, with_address=False),
        '<div class="sec">Таблиця 1. Відомості про нарахування заробітної плати (доходу, грошового забезпечення) '
        'застрахованим особам</div>', '<table style="font-size:6.5pt;table-layout:fixed"><colgroup>' + "".join(f'<col style="width:{w}px">' for _n, _t, w in D1_COLUMNS) + f'</colgroup><tr>{header}</tr>',
        "<tr>" + "".join(f'<th>{n}</th>' for n, _t, _w in D1_COLUMNS) + "</tr>", "".join(rows), "</table>",
        '<div class="note">* Серія (за наявності) та номер паспорта зазначаються фізичними особами, які через свої релігійні '
        'переконання відмовляються від прийняття реєстраційного номера облікової картки платника податків. '
        '** Код категорії застрахованої особи. *** Тип нарахувань. **** Місяць та рік нарахування.</div>',
        _sign(doc, head), "</div>"])


def _date(value):
    return formatdate(getdate(value), "dd.MM.yyyy") if value else ""


def pit_page(doc, head, pit):
    header = ('<tr><th rowspan="2" style="width:24px">№ з/п</th><th rowspan="2" style="width:80px">Реєстраційний номер '
              'облікової картки платника податків або серія (за наявності) та номер паспорта</th>'
              '<th colspan="2">Сума доходу (грн, коп.)</th><th colspan="2">Сума податку на доходи фізичних осіб (грн, коп.)</th>'
              '<th colspan="2">Сума військового збору (грн, коп.)</th><th rowspan="2" style="width:34px">Ознака доходу</th>'
              '<th rowspan="2" style="width:58px">Дата прийняття на роботу (дд.мм.рррр)</th>'
              '<th rowspan="2" style="width:58px">Дата звільнення з роботи (дд.мм.рррр)</th>'
              '<th rowspan="2" style="width:34px">Ознака податкової соціальної пільги</th>'
              '<th rowspan="2" style="width:30px">Ознака (0, 1)</th></tr>'
              '<tr><th>нарахованого</th><th>виплаченого</th><th>нарахованого</th><th>перерахованого</th>'
              '<th>нарахованого</th><th>перерахованого</th></tr>'
              '<tr>' + "".join(f"<th>{x}</th>" for x in ("1", "2", "3а", "3", "4а", "4", "5а", "5", "6", "7", "8", "9", "10")) + "</tr>")
    rows, totals = [], [0.0] * 6
    for n, r in enumerate(pit, 1):
        amounts = [flt(r.get(k)) for k in ("accrued", "paid", "pit_accrued", "pit_withheld", "military_levy_accrued",
                                            "military_levy_withheld")]
        totals = [a + b for a, b in zip(totals, amounts)]
        cells = ([f'<td class="c">{n}</td>', f'<td class="c">{_e(r.get("tin"))}</td>']
                 + [f'<td class="r">{money(a)}</td>' for a in amounts]
                 + [f'<td class="c">{_e(r.get("income_code"))}</td>', f'<td class="c">{_date(r.get("hire_date"))}</td>',
                    f'<td class="c">{_date(r.get("dismissal_date"))}</td>',
                    f'<td class="c">{_e(r.get("social_benefit_code") or "")}</td>',
                    f'<td class="c">{"0" if doc.get("report_type") in ("new_original", "correcting") else ""}</td>'])
        rows.append("<tr>" + "".join(cells) + "</tr>")
    rows.append('<tr><td colspan="2" class="b">Усього</td>' + "".join(f'<td class="r b">{money(x)}</td>' for x in totals)
                + '<td class="c">Х</td><td class="c">Х</td><td class="c">Х</td><td class="c">Х</td><td class="c">Х</td></tr>')
    employees = len({r.get("tin") for r in pit if r.get("income_code") == "101"})
    persons = len({r.get("tin") or r.get("full_name") for r in pit})
    pages = max(1, math.ceil(len(pit) / ROWS_PER_PAGE))
    section2 = ('<div class="sec">Розділ II. Оподаткування процентів, виграшів (призів) у лотерею</div><table>'
                '<tr><th>Показник</th><th>Сума нарахованого доходу</th><th>Сума виплаченого доходу</th>'
                '<th>Сума нарахованого податку</th><th>Сума перерахованого податку</th><th>Сума нарахованого військового збору</th>'
                '<th>Сума перерахованого військового збору</th></tr>'
                '<tr><td>Оподаткування процентів</td><td></td><td></td><td></td><td></td><td></td><td></td></tr>'
                '<tr><td>Оподаткування виграшів (призів) у лотерею</td><td></td><td></td><td></td><td></td><td></td><td></td></tr>'
                '</table><div class="sec">Розділ III. Розгорнута інформація про бюджетні гранти</div>'
                '<table><tr><th>№ з/п</th><th>Податковий номер</th><th>Номер договору</th><th>Дата договору</th>'
                '<th>Граничний термін виконання</th><th>Цільове призначення</th><th>Дата виконання</th><th>Сума гранту</th>'
                '<th>Використання сум гранту</th><th>Повернення коштів</th></tr>'
                '<tr><td class="c">—</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr></table>')
    return "".join([
        f"<style>{CSS}</style><div class='tc' style='width:860px'>",
        _head(doc, head, "Додаток 4ДФ<br><span style='font-weight:400'>до Податкового розрахунку сум доходу, нарахованого "
                         "(сплаченого) на користь платників податків — фізичних осіб, і сум утриманого з них податку, а також "
                         "сум нарахованого єдиного внеску<br>ВІДОМОСТІ ПРО СУМИ НАРАХОВАНОГО ДОХОДУ, УТРИМАНОГО ТА СПЛАЧЕНОГО "
                         "ПОДАТКУ НА ДОХОДИ ФІЗИЧНИХ ОСІБ ТА ВІЙСЬКОВОГО ЗБОРУ</span>", approved="", stamp=False),
        _type_row(doc), _period_row(doc), _payer_rows(doc, head, with_address=False),
        f'<table><tr><td class="code b">4</td><td>Працювало за трудовими договорами (контрактами)</td>'
        f'<td class="c b" style="width:80px">{employees or ""}</td></tr>'
        '<tr><td class="code b">5</td><td>Працювало за цивільно-правовими договорами</td><td class="c"></td></tr></table>',
        '<div class="sec">Розділ I. Суми доходу, нарахованого (сплаченого) на користь фізичних осіб, і суми утриманого з них '
        'податку, а також суми нарахованого (перерахованого) військового збору</div>',
        f'<table style="font-size:7pt">{header}{"".join(rows)}</table>',
        f'<table><tr><td>Кількість рядків (розділ I)</td><td class="c b">{len(pit)}</td><td>Кількість фізичних осіб '
        f'(розділ I)</td><td class="c b">{persons}</td><td>Кількість сторінок</td><td class="c b">{pages}</td></tr></table>',
        section2, _sign(doc, head), "</div>"])


def pages(doc, head):
    ssc, pit = ssc_rows(doc), pit_rows(doc)
    out = [title_page(doc, head, ssc, pit)]
    if ssc:
        out.append(d1_page(doc, head, ssc))
    if pit:
        out.append(pit_page(doc, head, pit))
    return out
