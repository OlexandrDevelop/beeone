# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of № 1-ПВ (квартальна) «Звіт із праці» for Держстат through the gateway of ДПС: S0301121 (наказ Держстату
від 15.04.2024 № 117, for the periods from 2025, the latest version in СКЗ 1.34.0.0; S0300106 of the old kind is the
form 7-тнв, not 1-ПВ). The values are those of the printed form (blanks/forms/stat_labour, the cells «П<line>_<column>»):

- I: `A<line>_1` all, `A<line>_2` women (3020…3080);
- III: `A<line>` the wage fund, thousands with one decimal (5010, 5020, 5030, 5051, 5090);
- IV: `A<line>` the average number, `B<line>` the wage fund, `C7010` the man-hours of the women (7010, 7030, 7040).

OBL / RAY (the codes of the region and the district of Держстат, required) are the first digits of the КОАТУУ of the
organization; a quarter without data is a «нульовий» report (ZERO_ZVIT).
"""

from decimal import Decimal, InvalidOperation

from frappe import _

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.blanks.forms import _staff_common as s
from beeone_app.tax_reporting.blanks.forms import stat_labour as blank
from beeone_app.tax_reporting.xml_forms import fin_statement as fs

SUB, VERSION = "011", "21"
XSD = f"S03{SUB}{VERSION}.xsd"
# the columns of section IV: «П7010_1» -> A7010, «_2» -> B7010, «_3» -> C7010
SECTION4 = {"1": "A", "2": "B", "3": "C"}


def number(text):
    """«1 234,5» of the printed form -> Decimal; empty -> None."""
    text = str(text or "").replace(" ", "").replace("\xa0", "").replace(",", ".")
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def element(cell):
    """«П3020_1» -> A3020_1, «П5010_1» -> A5010, «П7010_2» -> B7010."""
    line, _sep, column = cell[1:].partition("_")
    if line.startswith("3"):
        return f"A{line}_{column}"
    if line.startswith("5"):
        return f"A{line}"
    if line.startswith("7"):
        return f"{SECTION4.get(column, 'A')}{line}"
    return None


def body(doc):
    info = s.org_info(doc.organization)
    head_name, _tin = s.person(doc.organization, "head")
    code = fs.koatuu(doc.organization)
    names = fs.body_names(XSD)
    out = {
        "FIRM_EDRPOU": info.code, "FIRM_NAME": info.name, "FIRM_KVED": (info.kved or "").strip() or None,
        "OBL": code[:2], "RAY": code[2:5], "VIK_TEL": info.phone or None, "VIK_EMAIL": info.email or None,
        "RUK": head_name or None,
    }
    data = False
    for cell, text in blank.values(doc).items():
        name, value = element(cell), number(text)
        if name in names and value:
            out[name] = value
            data = True
    if not data:
        out["ZERO_ZVIT"] = 1
    return out


def documents(doc):
    if (doc.periodicity or "quarter") != "quarter":
        raise xml_export.XmlExportError(_("1-ПВ (квартальна) подається за квартал"))
    return [fs.document("S03", SUB, VERSION, body(doc), "1-ПВ (квартальна)")]
