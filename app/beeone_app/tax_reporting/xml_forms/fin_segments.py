# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of Ф6 «Інформація за сегментами» (П(С)БО 29, додаток 1): S0106007 of Держстат, filed through the gateway
of ДПС with the annual statements; the year only.

The table of the printed form (blanks/forms/fin_segments) in whole thousands: `A<row>_<column>` — the segment n in
the columns 3 + 2(n − 1) (the year) and 4 + 2(n − 1) (the previous year), «Усього» in 17 and 18; `S<column>` the name
of the segment over its columns. The rows HiveFirm does not fill (the financial and the other incomes, the
unallocated items 050, 150, 220, 260 in the columns 15–16, the liabilities, the capital investments, the geographic
sections 300–390) stay empty. The head of the body is that of the other S-forms: the name, the ЄДРПОУ, the КВЕД, the
head and the chief accountant, the КАТОТТГ of the organization when it has one."""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.blanks.forms import _staff_common as s
from beeone_app.tax_reporting.blanks.forms import fin_common as fc
from beeone_app.tax_reporting.blanks.forms import fin_segments as blank
from beeone_app.tax_reporting.xml_forms import fin_statement as fs

C_DOC, SUB, VERSION = "S01", "060", "07"
XSD = f"{C_DOC}{SUB}{VERSION}.xsd"


def body(doc):
    names = fs.body_names(XSD)
    info = s.org_info(doc.organization)
    head, _tin = s.person(doc.organization, "head")
    buh, _tin = s.person(doc.organization, "chief_accountant")
    katottg = frappe.db.get_value("Organization", doc.organization, "katottg")
    out = {"REP_NYEAR": getdate(doc.period_to).year, "FIRM_NAME": info.name, "FIRM_EDRPOU": info.code,
           "FIRM_KVED": (info.kved or "").strip() or None, "FIRM_RUK": head or None, "FIRM_BUH": buh or None,
           "KATOTTG": (katottg or "").strip() or None}
    cells, segment_names = blank.columns(doc)
    for column, name in segment_names.items():
        if name:
            out[f"S{column}"] = name
    for (row, column), value in cells.items():
        amount = fc.dec(round(flt(value)))  # whole thousands, as the single statements write them
        if amount:
            out[f"A{row}_{column}"] = amount
    return {k: v for k, v in out.items() if k in names and v not in (None, "")}


def documents(doc):
    if getdate(doc.period_to).month != 12:
        raise xml_export.XmlExportError(_("Інформація за сегментами (форма № 6) подається лише за рік"))
    return [fs.document(C_DOC, SUB, VERSION, body(doc), "Ф6 «Інформація за сегментами»")]
