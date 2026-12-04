# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""1-послуги (квартальна) «Обсяг реалізованих послуг» (наказ Держстату № 192 від 13.06.2019) on the blank of 1С
(ОбОбъемахРеализованныхУслуг «ФормаОтчета2023Кв»). The blank of 1С is the table and the signature only, so the page
starts with the head of the form and the block «Респондент» as on the approved form."""

from frappe.utils import getdate

from beeone_app.tax_reporting.blanks import render
from beeone_app.tax_reporting.blanks.forms import _staff_common as s

QUARTERS = {1: "I", 2: "II", 3: "III", 4: "IV"}


def pages(doc, head):
    info = s.org_info(doc.organization)
    end = getdate(doc.period_to)
    head_name, _tin = s.person(doc.organization, "head")
    rows = {r.row_code: r.value for r in doc.get("rows") or []}
    v = {"ПериодОтчета": f"{QUARTERS[(end.month - 1) // 3 + 1]} квартал {end.year} р.",
         "A01": s.num(rows.get("01.1"), 1), "A05": s.num(rows.get("01.2"), 1), "A02": s.num(rows.get("02.1"), 1),
         "ОргДиректорИмя": head_name, "Телефон": info.phone, "ЕлПочта": info.email, "ЕДРПОУ": info.code}
    for code, value in rows.items():
        if code.startswith("M"):
            v[f"B{int(code[1:]):02d}"] = s.num(value, 1)
    sheet = s.sheet("stat_services", last_row=27)
    # the column 2 «без ПДВ» (cells 30–36) is beyond the print area 1С keeps for the sheet
    sheet["names"]["ОбластьПечатиПоШирине"] = [0, -1, 36, -1]
    title = (
        '<table class="plain" style="width:100%"><tr><td style="width:55%"></td><td style="font-size:7.5pt">'
        'ЗАТВЕРДЖЕНО<br>Наказ Державної служби статистики України<br>13.06.2019 № 192</td></tr></table>'
        '<h1>ДЕРЖАВНЕ СТАТИСТИЧНЕ СПОСТЕРЕЖЕННЯ</h1>'
        '<p class="sub">Конфіденційність статистичної інформації забезпечується відповідно до статті 29 '
        'Закону України «Про офіційну статистику»</p>'
        f'<h1>ОБСЯГ РЕАЛІЗОВАНИХ ПОСЛУГ<br>за {s.e(v["ПериодОтчета"])}</h1>'
        f'{s.respondent(info)}'
    )
    return [s.page(title) + f'<style>{render.CSS}</style>' + render.html(sheet, v)]
