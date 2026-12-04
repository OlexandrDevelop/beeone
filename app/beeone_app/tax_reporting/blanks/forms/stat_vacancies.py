# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""3-ПН «Інформація про попит на робочу силу (вакансії)» (наказ Мінекономіки № 1418 від 12.04.2022 / у редакції 2022)
on the blank of 1С (3ПН «ФормаОтчета2022»): the respondent, the kind of the information, the table «Основні дані про
вакансію(ї)» (the position and the number of the vacancies are the lines 3 and 2 of the report, entered by hand). The
appendix «Відомості про вакансію(ї)» (below the form in 1С) is filled by hand on the site of the employment centre."""

from frappe.utils import getdate

from beeone_app.tax_reporting.blanks.forms import _staff_common as s


def pages(doc, head):
    info = s.org_info(doc.organization)
    head_name, _tin = s.person(doc.organization, "head")
    buh_name, _tin = s.person(doc.organization, "chief_accountant")
    rows = {r.row_code: r for r in doc.get("rows") or []}
    v = {"Организация": info.name, "Руководитель": head_name, "FIRM_ADR": info.address,
         "N10" if info.place == info.address else "N11": "X", "АдресОрг": "" if info.place == info.address else info.place,
         "ЕлПочта": info.email, "Телефон": info.phone, "Ответственный": buh_name or head_name,
         "ОтвТелефон": info.phone, "ОтвЕлПочта": info.email,
         "HZU" if doc.get("report_type") == "correcting" else "HZ": "X",
         "ДатаПодписи": s.day(doc.get("filed_on") or doc.get("posting_date") or getdate())}
    s.digits("ЕДРПОУ", info.code, 10, v, sep="_")
    position = rows.get("3")
    count = rows.get("2")
    if (position and position.text_value) or (count and count.value):
        v["R0001G1S"] = (position.text_value if position else "") or ""
        v["R0001G2"] = s.num(count.value if count else 0)
        v["R0001G6S"] = info.place
    return [(s.sheet("stat_vacancies", last_row=65), v, {})]
