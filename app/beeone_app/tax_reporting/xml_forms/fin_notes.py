# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of Ф5 «Примітки до річної фінансової звітності» for ДПС: J0901301 (наказ Мінфіну № 1591 від 09.12.2011,
from 2012, the only version in СКЗ 1.34.0.0), the year only. The cells of the printed form (blanks/forms/fin_notes:
«П<row>_<column>», hryvnias) in whole thousands as `R<row 4 digits>G<column>` («П951» — column 3); the sections
HiveFirm has no data for stay empty."""

import re

from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.blanks.forms import fin_notes as blank
from beeone_app.tax_reporting.forms import common as c
from beeone_app.tax_reporting.xml_forms import fin_statement as fs

SUB, VERSION = "013", "01"
XSD = f"J09{SUB}{VERSION}.xsd"


def element(cell):
    """«П080_3» -> R0080G3, «П951» -> R0951G3."""
    found = re.fullmatch(r"П(\d+)(?:_(\d+))?", cell)
    return f"R{int(found.group(1)):04d}G{found.group(2) or 3}" if found else None


def values(doc):
    """({element: thousands}, [cells the XSD has no element for])."""
    names = fs.body_names(XSD)
    out, unknown = {}, []
    for cell, value in blank.cells(doc).items():
        name = element(cell)
        if name not in names:
            unknown.append(cell)
            continue
        amount = c.thousands(value)
        if amount:
            out[name] = amount
    return out, unknown


def documents(doc):
    if getdate(doc.period_to).month != 12:
        raise xml_export.XmlExportError(_("Примітки до фінансової звітності (форма № 5) подаються лише за рік"))
    body, _unknown = values(doc)
    return [fs.document("J09", SUB, VERSION, {**fs.header(doc, XSD), **body}, "Ф5 «Примітки до річної фінансової звітності»")]
