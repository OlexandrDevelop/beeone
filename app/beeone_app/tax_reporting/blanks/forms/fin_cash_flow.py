# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ф3 «Звіт про рух грошових коштів (за прямим методом)» on the blank of 1С (fin_cash_flow): the period (the lines of
the report — a line changed by hand wins) and the same period of the previous year (counted again by
tax_reporting/forms/cash_flow.py); whole thousands, the payments in brackets as on the form."""

from frappe.utils import add_years, getdate

from beeone_app.tax_reporting.blanks import render
from beeone_app.tax_reporting.blanks.forms import fin_common as fc
from beeone_app.tax_reporting.forms import cash_flow

# the payments of the form are in brackets, the taxes by kind (3116…3118) too
BRACKETS = set(cash_flow.OUTFLOWS) | {"3116", "3117", "3118"}


def columns(doc):
    """{code: (current, previous)} in whole thousands."""
    start, end = fc.report_period(doc)
    current = cash_flow.compute(doc.organization, start, end)
    previous = cash_flow.compute(doc.organization, add_years(start, -1), add_years(end, -1))
    for row in doc.get("rows") or []:
        if row.row_code in current or row.get("is_manual"):
            current[row.row_code] = row.value
    codes = {code for _section, code, _title in cash_flow.LINES}
    return {code: (current.get(code, 0), previous.get(code, 0)) for code in codes}


def pages(doc, head):
    blank = render.load("fin_cash_flow")
    if not blank or not blank.get("sheets"):
        return []
    sheet = fc.prepare(blank["sheets"][0])
    values = fc.header(doc, head, sheet)
    for code, pair in columns(doc).items():
        for column, value in zip((3, 4), pair):
            name = fc.line_cell(sheet, "П", code, column)
            if name:
                values[name] = fc.amount(value, 0, brackets=code in BRACKETS and fc.dec(value) > 0)
    return [(sheet, values, {})]
