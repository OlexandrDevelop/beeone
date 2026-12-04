# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The excise tax declaration on its blank (1С ДекларацияАкцизногоНалога «ФормаОтчета2023», the declaration of a retail
seller — розділ Д): the lines of the report (forms/excise_return.py) are the lines of the form Д1, Д2, Д2.1, Д2.2.
The sheet of 1С holds the appendices 6, 8, 10 below the declaration: only the declaration (rows 0–98) is printed."""

from beeone_app.tax_reporting.blanks.forms import _common as c

LAST_ROW = 98
CELLS = {"Д1": "R500100G4", "Д2": "R500200G4", "Д2.1": "R500216G4", "Д2.2": "R500226G4"}


def pages(doc, head):
    sheet = c.sheet("excise_return", 0, LAST_ROW)
    if not sheet:
        return []
    org = c.organization(doc)
    end = c.year(doc)
    v = {"HZ" if (doc.get("report_type") or "original") == "original" else "HZN": c.X, "HNAME": head.get("HNAME"),
         "HTIN": org.edrpou or org.rnokpp or "", "HLOC": org.legal_address or "", "HTEL": org.phone or "",
         "HEMAIL": org.email or "", "HSTI": head.get("HSTI") or "", "HDATE1": head.get("HFILL"),
         "HDATE2": head.get("HFILL")}
    month = f"{int(doc.get('period_number') or 1):02d}" if doc.get("periodicity") == "month" else ""
    c.digits("DHZM", month, 2, v)
    c.digits("DHZY", end, 4, v)
    c.digits("HZIP", c.zip_code(org.legal_address), 5, v)
    r = c.rows(doc)
    for code, cell in CELLS.items():
        v[cell] = c.m(c.value(r, code))
    return [(sheet, v, {})]
