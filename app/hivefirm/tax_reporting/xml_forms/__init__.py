# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of each kind of the regulated reports: a module per Report Kind (`<kind>.py`) with
`documents(doc) -> [xml_export.Document]` — the main form first, then the appendices (tax_reporting/xml_export.py).

The values are the element names of the XSD of the form (tax_reporting/xsd); a plain element is `{name: value}`, a column
of a table is `{name: {rownum: value}}`. Numbers stay numbers (the XSD gives the fraction digits), dates are `date`.
"""

from frappe.utils import flt


def amount(value):
    """None for zero: an empty optional element is left out, as 1С does."""
    return round(flt(value), 2) or None
