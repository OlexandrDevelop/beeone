# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The forms 1С has no blank of, drawn by HiveFirm in the style of the blanks (A4, Arial 7–9 pt, bordered tables): the
head of the form as approved, the requisites of the payer, the lines / the table of the report, the signatures.

- звіт РРО (internal, not filed);
- the official forms without a 1С blank (1-підприємництво (річна), 1-ціни (пром), декларація про майновий стан і
  доходи, the typical form of the income and expenses, the free-form income record): _official_forms.
"""

import json

from frappe.utils import flt, formatdate, getdate

from beeone_app.tax_reporting.blanks.forms import _staff_common as s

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


# 1-підприємництво, 1-ціни (пром), the declaration of the property and income and the books are drawn after their
# verified approved texts in _official_forms (2026-11-24); the old names stay for the callers
from beeone_app.tax_reporting.blanks.forms._official_forms import (  # noqa: E402,F401
    enterprise_annual as enterprise_short,
    income_book,
    income_expense_book,
    prices_industry,
    property_income,
)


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
