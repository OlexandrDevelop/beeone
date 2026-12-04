# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of Ф3 «Звіт про рух грошових коштів (за прямим методом)» for ДПС: J0900904 (наказ Мінфіну № 627 від
27.06.2013, in force from the 2nd half of 2013, the latest version in СКЗ 1.34.0.0; the indirect method is J0901602 —
HiveFirm counts the direct one only). Whole thousands from the printed form (blanks/forms/fin_cash_flow): `R<line>G3`
the period, `R<line>G4` the same period of the previous year; the payments positive (the form puts them in brackets),
a net flow with its sign."""

from beeone_app.tax_reporting.blanks.forms import fin_cash_flow as blank
from beeone_app.tax_reporting.xml_forms import fin_statement as fs

SUB, VERSION = "009", "04"
XSD = f"J09{SUB}{VERSION}.xsd"


def documents(doc):
    body = {**fs.header(doc, XSD), **fs.lines(XSD, blank.columns(doc))}
    return [fs.document("J09", SUB, VERSION, body, "Ф3 «Звіт про рух грошових коштів»")]
