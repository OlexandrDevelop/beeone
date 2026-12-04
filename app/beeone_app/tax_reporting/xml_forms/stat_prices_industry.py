# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of № 1-ціни (пром) (місячна) «Звіт про ціни виробників промислової продукції» for Держстат through the
gateway of ДПС: S0401212 (наказ Держстату від 28.03.2024 № 66, from 2025; СКЗ 1.34.0.0, still current in 1.34.9.0).

The columns of the tables follow the printed form one by one (А, Б, В, 1–4 → G1S…G7): `T1RXXXXG1S` the name of the
product, `G2S` the unit, `G3S` the code by НПП, `G4` the price of the month, `G5` the price of the previous month (грн
with two decimals), `G6S` the code of the reason of the change, `G7` the cost of the products of own raw materials for
the previous year (September). T1 is Розділ 1 (sold in Ukraine), T2 — Розділ 2 (sold abroad).

The rows are those of the appendix «ЦП» of the report (forms/prices_industry: the own products sold in the month), all
in Розділ 1 as on the printed form. HiveFirm keeps neither the code by НПП (the list of products-representatives is
given to the respondent by Держстат) nor the reason of a change of the price: the respondent adds them in M.E.Doc /
the cabinet. A month without sales of own products is a «нульовий» report (ZERO_ZVIT).
"""

import json
from datetime import date

from frappe import _
from frappe.utils import flt, getdate

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.xml_forms import fin_statement as fs
from beeone_app.tax_reporting.xml_forms import statistics_2026

C_DOC, SUB, VERSION = "S04", "012", "12"
XSD = f"{C_DOC}{SUB}{VERSION}.xsd"
FIRST_DAY = date(2025, 1, 1)
TABLE = "ЦП"


def table(doc):
    return [json.loads(r.data or "{}") for r in sorted(doc.get("appendix_rows") or [], key=lambda r: r.line_no or 0)
            if r.appendix_code == TABLE]


def body(doc):
    out = statistics_2026.respondent(doc, fs.body_names(XSD))
    columns = {}
    for n, row in enumerate((r for r in table(doc) if r.get("product")), 1):
        for name, value in (("T1RXXXXG1S", row.get("product")), ("T1RXXXXG2S", row.get("uom")),
                            ("T1RXXXXG4", flt(row.get("price")) or None),
                            ("T1RXXXXG5", flt(row.get("price_previous")) or None)):
            if value not in (None, ""):
                columns.setdefault(name, {})[n] = value
    out.update(columns)
    if not columns:
        out["ZERO_ZVIT"] = 1
    return out


def documents(doc):
    if (doc.periodicity or "month") != "month":
        raise xml_export.XmlExportError(_("1-ціни (пром) подається за місяць"))
    if getdate(doc.period_from) < FIRST_DAY:
        raise xml_export.XmlExportError(_("XML 1-ціни (пром) формується за формою S0401212 — з 2025 року"))
    return [fs.document(C_DOC, SUB, VERSION, body(doc), "1-ціни (пром) (місячна)")]
