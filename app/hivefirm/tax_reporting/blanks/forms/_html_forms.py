# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The forms 1С has no blank of, drawn by HiveFirm in the style of the blanks (A4, Arial 7–9 pt, bordered tables): the
head of the form as approved, the requisites of the payer, the lines / the table of the report, the signatures.

- 1-підприємництво (коротка) (річна) — Держстат;
- 1-ціни (пром) (місячна) — Держстат;
- податкова декларація про майновий стан і доходи (ФОП на загальній системі) with the calculation of the tax
  liabilities from the business activity (додаток Ф3 / розділ IV);
- книга обліку доходів; книга обліку доходів і витрат;
- звіт РРО (internal, not filed).
"""

import json

from frappe.utils import flt, formatdate, getdate

from hivefirm.tax_reporting.blanks.forms import _staff_common as s

MONTHS = ("січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень", "жовтень",
          "листопад", "грудень")
TYPES = {"original": "Звітна", "new_original": "Звітна нова", "correcting": "Уточнююча"}


def _period(doc):
    start, end = getdate(doc.period_from), getdate(doc.period_to)
    if doc.periodicity == "month":
        return f"{MONTHS[end.month - 1]} {end.year} р."
    if doc.periodicity == "quarter":
        return f"{(end.month - 1) // 3 + 1} квартал {end.year} р."
    if doc.periodicity == "year":
        return f"{end.year} рік"
    return f"з {s.day(start)} по {s.day(end)}"


def _table(doc, code):
    rows = [r for r in doc.get("appendix_rows") or [] if r.appendix_code == code]
    return [json.loads(r.data or "{}") for r in sorted(rows, key=lambda r: r.line_no or 0)]


def _lines(doc):
    return [r for r in doc.get("rows") or []]


def _approved(text):
    return f'<div class="approved">{text}</div>'


def _type_boxes(doc):
    kind = doc.get("report_type") or "original"
    return " ".join(f'<span style="border:1px solid #000;display:inline-block;width:12px;text-align:center">'
                    f'{"X" if k == kind else "&nbsp;"}</span> {s.e(t)}' for k, t in TYPES.items())


def _stat_head(doc, info, title, form, approved, deadline):
    return (
        '<table class="plain"><tr><td style="width:58%"></td><td style="font-size:7.5pt">'
        f'{approved}</td></tr></table>'
        '<h1>ДЕРЖАВНЕ СТАТИСТИЧНЕ СПОСТЕРЕЖЕННЯ</h1>'
        '<p class="sub">Конфіденційність статистичної інформації забезпечується відповідно до статті 29 Закону України '
        '«Про офіційну статистику»</p>'
        f'<h1>{title}<br>за {s.e(_period(doc))}</h1>'
        f'<table><tr><th style="width:62%">Подають</th><th>Термін подання</th><th>{s.e(form)}</th></tr>'
        f'<tr><td>Юридичні особи, відокремлені підрозділи юридичних осіб — органу державної статистики</td>'
        f'<td class="c">{s.e(deadline)}</td><td class="c">(відповідно до вибірки)</td></tr></table>'
        f'{s.respondent(info)}'
    )


def _footer(doc, info):
    return (s.signatures(doc.organization, (("head", "Керівник (власник) або уповноважена особа"),))
            + f'<p>телефон: {s.e(info.phone)} &nbsp; електронна пошта: {s.e(info.email)}</p>')


# ---------------------------------------------------------------- 1-підприємництво (коротка)

ENTERPRISE_LINES = {  # the code of the line of the form, the unit
    "revenue": ("01", "тис. грн"), "cost_of_sales": ("02", "тис. грн"), "employees_avg": ("03", "осіб"),
    "payroll_fund": ("04", "тис. грн"),
}


def enterprise_short(doc):
    info = s.org_info(doc.organization)
    rows = []
    for r in _lines(doc):
        code, unit = ENTERPRISE_LINES.get(r.row_code, (r.row_code, ""))
        rows.append([s.e(r.row_title), f'<span class="c">{code}</span>', s.e(unit),
                     s.e(r.text_value) or s.num(r.value, 0)])
    body = _stat_head(doc, info, "ЗВІТ ПРО ОСНОВНІ ПОКАЗНИКИ ДІЯЛЬНОСТІ ПІДПРИЄМСТВА",
                      "Форма № 1-підприємництво (коротка) (річна)",
                      "ЗАТВЕРДЖЕНО<br>Наказ Державної служби статистики України", "не пізніше 1 травня")
    body += "<h2>Розділ 1. Основні економічні показники</h2>"
    body += s.grid([["Найменування показника", "Код рядка", "Одиниця виміру", "Значення"],
                    ["А", "Б", "В", "1"]], rows, widths=["58%", "10%", "14%", "18%"], numeric_from=3)
    return s.page(body + _footer(doc, info))


# ---------------------------------------------------------------- 1-ціни (пром)

def prices_industry(doc):
    info = s.org_info(doc.organization)
    table = _table(doc, "ЦП")
    rows = [[s.e(r.get("row_no")), s.e(r.get("product")), s.e(r.get("uom")), s.money(r.get("price_previous")),
             s.money(r.get("price")), s.num(r.get("index"), 1)] for r in table]
    if not rows:
        rows = [["", "Продажів власної продукції у звітному місяці немає", "", "", "", ""]]
    body = _stat_head(doc, info, "ЗВІТ ПРО ЦІНИ ВИРОБНИКІВ ПРОМИСЛОВОЇ ПРОДУКЦІЇ", "Форма № 1-ціни (пром) (місячна)",
                      "ЗАТВЕРДЖЕНО<br>Наказ Державної служби статистики України", "не пізніше 5-го числа після звітного місяця")
    body += "<h2>Ціни виробників на представники промислової продукції (без ПДВ, акцизного податку)</h2>"
    body += s.grid([["№ з/п", "Найменування продукції-представника", "Одиниця виміру",
                     "Ціна за попередній місяць, грн", "Ціна за звітний місяць, грн", "Індекс цін, %"],
                    ["А", "Б", "В", "1", "2", "3"]], rows, widths=["6%", "44%", "10%", "14%", "14%", "12%"],
                   numeric_from=3)
    return s.page(body + _footer(doc, info))


# ---------------------------------------------------------------- the FOP tax forms

def _fop_head(doc, info, title, approved):
    return (
        _approved(approved)
        + f'<h1>{title}</h1>'
        + f'<p class="c">{_type_boxes(doc)}</p>'
        + '<table>'
        + f'<tr><td style="width:40%">Звітний (податковий) період</td><td>{s.e(_period(doc))}</td></tr>'
        + f'<tr><td>Прізвище, ім\'я, по батькові (за наявності) платника податку</td><td>{s.e(info.name)}</td></tr>'
        + f'<tr><td>Реєстраційний номер облікової картки платника податків (РНОКПП)</td><td>{s.e(info.code)}</td></tr>'
        + f'<tr><td>Податкова адреса (місце проживання)</td><td>{s.e(info.address)}</td></tr>'
        + f'<tr><td>Контролюючий орган</td><td>{s.e(doc.get("tax_office_code") or "")}</td></tr>'
        + f'<tr><td>Телефон, e-mail</td><td>{s.e(info.phone)} {s.e(info.email)}</td></tr></table>'
    )


def property_income(doc):
    info = s.org_info(doc.organization)
    rows = [[f'<span class="c">{s.e(r.row_code)}</span>', s.e(r.row_title),
             s.e(r.text_value) or s.money(r.value)] for r in _lines(doc)]
    body = _fop_head(doc, info, "ПОДАТКОВА ДЕКЛАРАЦІЯ<br>ПРО МАЙНОВИЙ СТАН І ДОХОДИ",
                     "ЗАТВЕРДЖЕНО<br>Наказ Міністерства фінансів України<br>02.10.2015 № 859<br>"
                     "(у редакції наказу Міністерства фінансів України чинної на звітний період)")
    body += ("<h2>Розрахунок податкових зобов'язань з податку на доходи фізичних осіб та військового збору "
             "від провадження господарської діяльності (додаток Ф3)</h2>")
    body += s.grid([["№ рядка", "Показник", "Сума, грн"]], rows, widths=["10%", "68%", "22%"], numeric_from=2)
    body += ('<p>Інформація, наведена в декларації, є достовірною.</p>'
             + s.signatures(doc.organization, (("head", "Платник податку"),)))
    return s.page(body)


def _book(doc, title, sections):
    info = s.org_info(doc.organization)
    body = (_approved("ЗАТВЕРДЖЕНО<br>Наказ Міністерства фінансів України")
            + f'<h1>{title}</h1>'
            + '<table>'
            + f'<tr><td style="width:40%">Прізвище, ім\'я, по батькові (найменування) платника</td><td>{s.e(info.name)}</td></tr>'
            + f'<tr><td>РНОКПП / код ЄДРПОУ</td><td>{s.e(info.code)}</td></tr>'
            + f'<tr><td>Податкова адреса</td><td>{s.e(info.address)}</td></tr>'
            + f'<tr><td>Період</td><td>{s.e(_period(doc))}</td></tr></table>')
    for heading, head, rows, widths, numeric in sections:
        if heading:
            body += f"<h2>{heading}</h2>"
        body += s.grid(head, rows or [[""] * len(head[0])], widths=widths, numeric_from=numeric)
    body += s.signatures(doc.organization, (("head", "Платник податку (керівник)"),))
    return s.page(body)


def income_book(doc):
    table = _table(doc, "КД")
    rows = []
    for r in table:
        if r.get("line_no") in (None, "") and not r.get("entry_date"):
            rows.append(["", f'<span class="b">{s.e(r.get("description") or "Разом")}</span>', "",
                         f'<span class="b">{s.money(r.get("period_total") or r.get("amount"))}</span>', "", ""])
            continue
        rows.append([s.e(r.get("line_no")), s.day(r.get("entry_date")), s.e(r.get("description") or ""),
                     s.money(r.get("amount")), s.money(r.get("vat_amount")), s.money(r.get("cumulative"))])
    head = [["№ з/п", "Дата (число, місяць, рік)", "Зміст операції / документ", "Сума доходу, грн",
             "у т. ч. ПДВ, грн", "Дохід наростаючим підсумком з початку року, грн"], ["1", "2", "3", "4", "5", "6"]]
    return _book(doc, "КНИГА ОБЛІКУ ДОХОДІВ", [("", head, rows, ["6%", "13%", "39%", "14%", "12%", "16%"], 3)])


def income_expense_book(doc):
    table = _table(doc, "КДВ")
    sections, current, rows = [], None, []
    for r in table:
        section = r.get("section") or ""
        if section != current and rows:
            sections.append((current, rows))
            rows = []
        current = section
        total = not r.get("entry_date")
        rows.append([s.e(r.get("line_no") or ""), s.day(r.get("entry_date")),
                     (f'<span class="b">{s.e(r.get("description") or "")}</span>' if total else
                      s.e(" / ".join(x for x in (r.get("description"), r.get("source_document")) if x))),
                     s.e(r.get("proof_document") or ""),
                     f'<span class="b">{s.money(r.get("amount"))}</span>' if total else s.money(r.get("amount"))])
    if rows:
        sections.append((current, rows))
    head = [["№ з/п", "Дата", "Зміст операції", "Документ, що підтверджує", "Сума, грн"], ["1", "2", "3", "4", "5"]]
    widths = ["6%", "12%", "44%", "22%", "16%"]
    return _book(doc, "КНИГА ОБЛІКУ ДОХОДІВ І ВИТРАТ",
                 [(f"Розділ: {s.e(name)}", head, r, widths, 4) for name, r in sections]
                 or [("", head, [], widths, 4)])


# ---------------------------------------------------------------- the RRO report (internal)

RETAIL_COLUMNS = (("z_report_no", "№ Z-звіту", None), ("z_sell_cash", "Продано готівкою (Z)", 2),
                  ("z_sell_card", "Продано карткою (Z)", 2), ("z_returns", "Повернення (Z)", 2),
                  ("sell_receipts", "За чеками: продаж", 2), ("return_receipts", "За чеками: повернення", 2),
                  ("z_difference", "Різниця Z / чеки", 2), ("service_in", "Службове внесення", 2),
                  ("service_out", "Службова видача", 2), ("book_income", "У книзі доходів", 2))


def retail_report(doc):
    info = s.org_info(doc.organization)
    table = _table(doc, "РРО")
    rows = []
    for r in table:
        rows.append([s.e(r.get(k)) if digits is None else s.money(r.get(k)) for k, _t, digits in RETAIL_COLUMNS])
    body = (f'<h1>ЗВІТ ПРО ОПЕРАЦІЇ ЗА ПРРО / РРО<br>за {s.e(_period(doc))}</h1>'
            '<p class="sub">(внутрішній звіт, не подається)</p>'
            f'<table class="plain"><tr><td>Організація: <b>{s.e(info.name)}</b>, код {s.e(info.code)}</td></tr></table>')
    body += s.grid([[t for _k, t, _d in RETAIL_COLUMNS]], rows or [["Операцій за період немає"] + [""] * 9],
                   numeric_from=1)
    body += s.signatures(doc.organization, (("head", "Керівник"), ("chief_accountant", "Головний бухгалтер")))
    return s.page(body)
