# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""10-ПОІ «Звіт про зайнятість і працевлаштування осіб з інвалідністю» (наказ Мінсоцполітики № 591 від 27.08.2020) on the
blank of 1С (10ПИ «ФормаОтчета2020»): the respondent with its codes, the bank, and the lines 01–06 of the report; the
line 02 is split by sex and by age (columns 2, 3, 8–13; the place of residence — columns 4–7 — HiveFirm does not keep).
The appendix of the separate subdivisions (below the form) is not printed."""

from frappe.utils import getdate

from beeone_app.tax_reporting.blanks.forms import _staff_common as s
from beeone_app.tax_reporting.forms.staff import _is_disabled

# the columns of the line 02: 2 / 3 — men / women, 8–13 — men / women of 18–35, 36–60, over 60
AGES = ((8, 18, 35), (10, 36, 60), (12, 61, 200))


def _split(doc):
    """{column: average number} of the staff with a disability by sex and age (line 02)."""
    end = getdate(doc.period_to)
    out = {}
    for column, woman in ((2, False), (3, True)):
        out[column] = s.average(doc.organization, doc.period_from, doc.period_to,
                                where=lambda p, w=woman: _is_disabled(p) and s.women(p) == w)
        for start, low, high in AGES:
            out[start + int(woman)] = s.average(
                doc.organization, doc.period_from, doc.period_to,
                where=lambda p, w=woman, lo=low, hi=high: _is_disabled(p) and s.women(p) == w
                and s.age(p, end) is not None and lo <= s.age(p, end) <= hi)
    return out


def pages(doc, head):
    info = s.org_info(doc.organization)
    head_name, _tin = s.person(doc.organization, "head")
    buh_name, _tin = s.person(doc.organization, "chief_accountant")
    rows = {r.row_code: r for r in doc.get("rows") or []}

    def value(code, digits=0):
        r = rows.get(code)
        return s.num(r.value, digits) if r else ""

    values = {
        "PERIOD": str(getdate(doc.period_to).year), "HNAME": info.name, "ADRESS": info.address, "ADRESS1": info.place,
        "ЕДРПОУ": info.code, "КВЕД": info.kved, "ФормаФин": "2", "БАНК": info.bank, "МФО": info.mfo,
        "РСЧЕТ": info.iban, "РУКОВОДИТЕЛЬ": head_name, "ГЛАВБУХ": buh_name, "Телефон": info.phone, "email": info.email,
        "R_01": value("01"), "R_02": value("02"), "R_03": value("03"), "R_04": value("04", 1),
        "R_05": value("05", 2), "R_06": value("06", 2),
    }
    for column, number in _split(doc).items():
        values[f"R_{column}2"] = s.num(number)
    return [(s.sheet("stat_disabled", last_row=49), values, {})]
