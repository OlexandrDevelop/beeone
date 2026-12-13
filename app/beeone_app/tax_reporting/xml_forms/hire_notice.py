# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The XML of the «Повідомлення про прийняття працівника на роботу» (додаток 1 до постанови КМУ № 413 від
17.06.2015): J3001005 (у редакції постанови № 184 від 21.02.2025, from 01.05.2025) and J3001004 (постанова № 967 від
23.08.2024, 01.12.2024–30.04.2025) — the register of the forms of СКЗ 1.34.0.0 (spr_ver.xml, C_DOC J30 / 010).

A row per employee hired by the posted «Прийом, переведення, звільнення» of the period, from the blank module
(blanks/forms/hire_notice.py): category (5), РНОКПП (6), the name (8), the citizenship (9, v5: 1 — Україна), the number
(10) and the date (11) of the order, the first day of the work (12). Column 7 (УНЗР, v5) is not kept in BeeOne.
An individual entrepreneur files the same form with the code F30 (F3001005 / F3001004): the XSD differ from J30 only in
C_DOC and in HTIN (РНОКПП, not ЄДРПОУ); HNAME is the full name of the entrepreneur, the head and the accountant are not
required — without a responsible person the footer (HKBOS / HBOS) is the entrepreneur.
The notice has no reporting period: PERIOD_TYPE is the month of the end of the period of the report.
"""

from datetime import date

from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.blanks.forms import _staff_common as staff
from beeone_app.tax_reporting.blanks.forms import hire_notice as blank
from beeone_app.tax_reporting.xml_export import Document, XmlExportError
from beeone_app.tax_reporting.xml_forms.tax_calc_pit import fill_date

C_DOC, C_DOC_SUB = "J30", "010"
C_DOC_FOP = "F30"  # the same form of an individual entrepreneur: F3001005 / F3001004, HTIN is the РНОКПП
# (first day of the version, version of the file name, C_DOC_VER of the XSD — one digit there)
VERSIONS = ((date(2024, 12, 1), "04", "4"), (date(2025, 5, 1), "05", "5"))


def version_of(day):
    found = None
    for start, version, fixed in VERSIONS:
        if getdate(day) >= start:
            found = (version, fixed)
    if not found:
        raise XmlExportError(_("XML повідомлення про прийняття працівника до 01.12.2024 не формується"))
    return found


def _day(text):
    """A date of the blank (дд.мм.рррр) back to a date."""
    if not text:
        return None
    d, m, y = text.split(".")
    return date(int(y), int(m), int(d))


def documents(doc) -> list[Document]:
    rows = blank.rows(doc)
    if not rows:
        raise XmlExportError(_("За період звіту немає прийнятих працівників"))
    # the notice is not a periodic report: the head of the file takes the month of the end of the period
    if (doc.get("periodicity") or "custom") not in ("month", "quarter", "half_year", "nine_months", "year"):
        doc.periodicity = "month"
    fill = fill_date(doc)
    version, fixed = version_of(fill)
    info = staff.org_info(doc.organization)
    head_name, head_tin = staff.person(doc.organization, "head")
    buh_name, buh_tin = staff.person(doc.organization, "chief_accountant")
    if info.individual and not (head_name and head_tin):
        # F30 has the same footer: the entrepreneur signs (no head or accountant is required of him)
        head_name, head_tin = info.name, info.code
    if not (head_name and head_tin):
        raise XmlExportError(_("Не вказано керівника організації з РНОКПП (відповідальні особи)"))
    body = {"HPAGES": 1, "H01": True, "HTIN": info.code, "HNAME": info.name}
    columns = {}

    def put(name, n, value):
        if value not in (None, ""):
            columns.setdefault(name, {})[n] = value

    for n, r in enumerate(rows, 1):
        if not r["G6S"]:
            raise XmlExportError(_("У працівника {0} немає РНОКПП").format(r["G81S"]))
        put("T1RXXXXG5", n, int(r["G5"]))
        put("T1RXXXXG6S", n, r["G6S"])
        put("T1RXXXXG81S", n, r["G81S"])
        put("T1RXXXXG82S", n, r["G82S"])
        put("T1RXXXXG83S", n, r["G83S"])
        if version == "05":
            put("T1RXXXXG9", n, 1)  # громадянин України: BeeOne keeps no citizenship
            put("T1RXXXXG10S", n, r["G9S"])
            put("T1RXXXXG11D", n, _day(r["G10D"]))
            put("T1RXXXXG12D", n, _day(r["G11D"]))
        else:
            put("T1RXXXXG9S", n, r["G9S"])
            put("T1RXXXXG10D", n, _day(r["G10D"]))
            put("T1RXXXXG11D", n, _day(r["G11D"]))
    body.update(columns)
    body.update({"HFILL": fill, "HKBOS": head_tin, "HBOS": head_name})
    if buh_name and buh_tin:
        body.update({"HKBUH": buh_tin, "HBUH": buh_name})
    return [Document(C_DOC_FOP if info.individual else C_DOC, C_DOC_SUB, version, body, title=_("Повідомлення про прийняття працівника на роботу"),
                     head={"C_DOC_VER": fixed})]
