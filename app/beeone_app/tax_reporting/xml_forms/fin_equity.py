# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of Ф4 «Звіт про власний капітал» for ДПС: J0901005 (наказ Мінфіну № 627 від 27.06.2013, the latest version
in СКЗ 1.34.0.0). The table of the printed form (blanks/forms/fin_equity: the appendix «Ф4» of the report or the
ledger) in whole thousands: `R<line>G<column>` with the columns 3 зареєстрований … 9 вилучений, 10 разом; the
unpaid and the withdrawn capital with a minus, so the column 10 is the sum of the columns 3–9."""

from beeone_app.tax_reporting.blanks.forms import fin_equity as blank
from beeone_app.tax_reporting.xml_forms import fin_statement as fs

SUB, VERSION = "010", "05"
XSD = f"J09{SUB}{VERSION}.xsd"


def documents(doc):
    keys = sorted(blank.COLUMNS, key=blank.COLUMNS.get)
    columns = tuple(blank.COLUMNS[k] for k in keys)
    data = {code: tuple(row.get(k) for k in keys) for code, row in blank.matrix(doc).items()}
    body = {**fs.header(doc, XSD), **fs.lines(XSD, data, columns=columns)}
    return [fs.document("J09", SUB, VERSION, body, "Ф4 «Звіт про власний капітал»")]
