# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of № 1-послуги (квартальна) «Звіт про обсяги реалізованих послуг» for Держстат through the gateway of ДПС:
S2601008 (наказ Держстату від 27.06.2025 № 107, from the report for I quarter 2026; СКЗ 1.34.9.0).

Row 100 «Усього» of the form, тис. грн with one decimal, without VAT: `A100_1` гр.1 the quarter (the line «01.2» of the
report — the services without VAT), `A100_2`…`A100_4` гр.2–4 the first, second, third month of the quarter (the lines
«M<month>» of the report). The breakdown by КВЕД (table T1) is not filled: the order of its columns in the XSD
(G1, G2S, G3, G4, G5, G6S, G7) does not follow the printed form (№, КВЕД, назва, гр.1–4) and is not described in a
public source — the respondent adds the rows in M.E.Doc / the cabinet. A quarter without services is a «нульовий»
report (ZERO_ZVIT). The form of 2025 (S2601007, наказ № 97) is not exported.
"""

from datetime import date

from frappe import _
from frappe.utils import flt, getdate

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.xml_forms import fin_statement as fs
from beeone_app.tax_reporting.xml_forms import statistics_2026

C_DOC, SUB, VERSION = "S26", "010", "08"
XSD = f"{C_DOC}{SUB}{VERSION}.xsd"
FIRST_DAY = date(2026, 1, 1)


def body(doc):
    names = fs.body_names(XSD)
    rows = {str(r.row_code): r.value for r in doc.get("rows") or []}
    first = getdate(doc.period_from).month
    out = statistics_2026.respondent(doc, names)
    values = {"A100_1": rows.get("01.2")}
    for n in range(3):
        values[f"A100_{n + 2}"] = rows.get(f"M{first + n}")
    data = {k: flt(v) for k, v in values.items() if k in names and flt(v)}
    out.update(data)
    if not data:
        out["ZERO_ZVIT"] = 1
    return out


def documents(doc):
    if (doc.periodicity or "quarter") != "quarter":
        raise xml_export.XmlExportError(_("1-послуги (квартальна) подається за квартал"))
    if getdate(doc.period_from) < FIRST_DAY:
        raise xml_export.XmlExportError(
            _("XML 1-послуги формується за формою S2601008 — зі звіту за I квартал 2026 року"))
    return [fs.document(C_DOC, SUB, VERSION, body(doc), "1-послуги (квартальна)")]
