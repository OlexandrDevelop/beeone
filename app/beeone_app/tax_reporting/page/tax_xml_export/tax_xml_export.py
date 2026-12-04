# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import frappe

from beeone_app.tax_reporting.data.report_kinds import FIN_STATEMENT_FORMS, TAX_INVOICE_FORMS

ALLOWED_ROLES = {"Administrator", "Адміністратор", "Бухгалтер"}

# Rules of docs/звітність/xml-формати.md.
ENCODING = "windows-1251"
XML_DECLARATION = '<?xml version="1.0" encoding="windows-1251"?>'
ROOT_ELEMENT = "DECLAR"
SOURCE_DOCUMENT_TYPES = ["Регламентований звіт", "Податкова накладна", "Розрахунок коригування"]

# Parameters of the page in the order of the docs.
PARAMETERS = [
    {"fieldname": "source_document", "label": "Об'єкт", "reqd": 1, "read_only": 1},
    {"fieldname": "fill_date", "label": "Дата заповнення", "reqd": 1},
]


@frappe.whitelist()
def get_layout() -> dict:
    """Return the static structure of the page; reads and writes nothing."""
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles()):
        frappe.throw("Недостатньо прав для відкриття сторінки", frappe.PermissionError)
    return {
        "encoding": ENCODING,
        "xml_declaration": XML_DECLARATION,
        "root": ROOT_ELEMENT,
        "source_document_types": list(SOURCE_DOCUMENT_TYPES),
        "parameters": [dict(p) for p in PARAMETERS],
        # form codes come from the Report Kind catalog data, the page and the generator hold none of their own
        "tax_invoice_forms": {k: dict(v) for k, v in TAX_INVOICE_FORMS.items()},
        "fin_statement_forms": {k: [dict(f) for f in v] for k, v in FIN_STATEMENT_FORMS.items()},
    }
