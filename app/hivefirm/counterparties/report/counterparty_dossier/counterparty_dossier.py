"""Script Report «Counterparty Dossier» (KNT-054): skeleton; section content is in dossier.py builders."""

import frappe

from hivefirm.counterparties import dossier


def execute(filters=None):
    filters = frappe._dict(filters or {})
    sections = dossier.build_sections(filters)
    columns = [{"fieldname": "section", "label": "Section", "fieldtype": "Data", "width": 240}]
    data = [{"section": section["title"]} for section in sections]
    message = "<br>".join(frappe.utils.escape_html(line) for line in dossier.build_header(filters))
    return columns, data, message, None, None, sections
