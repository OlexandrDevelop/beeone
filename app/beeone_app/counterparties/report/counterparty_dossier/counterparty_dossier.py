"""Script Report «Counterparty Dossier» (KNT-054): skeleton; section content is in dossier.py builders."""

import frappe

from beeone_app.counterparties import dossier

REPORT = "Counterparty Dossier"


def get_report_structure(filters=None):
    """The tab «Структура»: the dossier is a card of one counterparty made of fixed sections (dossier.py), so it
    has no levels and no resources; the tab is there for the same settings dialog as the other reports."""
    from beeone_app.administration.report import report_structure

    return report_structure.build()


def _cell(value):
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return "✓" if value else ""
    if isinstance(value, float):
        return f"{value:,.2f}".replace(",", " ").replace(".", ",")
    return frappe.utils.escape_html(str(value))


def sections_html(sections):
    """The tables of the sections (the report grid holds only the section titles)."""
    parts = []
    for section in sections:
        columns = section.get("columns") or []
        head = "".join(f"<th>{frappe.utils.escape_html(str(frappe._(c.get('label') or c.get('fieldname'))))}</th>" for c in columns)
        body = "".join(
            "<tr>" + "".join(f"<td>{_cell(row.get(c['fieldname']))}</td>" for c in columns) + "</tr>"
            for row in section.get("rows") or []
        )
        totals = section.get("totals") or {}
        if totals:
            body += "<tr>" + "".join(f"<th>{_cell(totals.get(c['fieldname']))}</th>" for c in columns) + "</tr>"
        parts.append(
            f"<div class='dossier-section' data-section='{section['id']}'><h5>{frappe.utils.escape_html(section['title'])}</h5>"
            f"<table class='table table-bordered table-sm'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
        )
    return "".join(parts)


def execute(filters=None):
    filters = frappe._dict(filters or {})
    columns = [{"fieldname": "section", "label": "Section", "fieldtype": "Data", "width": 240}]
    if not filters.get("counterparty"):
        return columns, [], "", None, None, []
    sections = dossier.build_sections(filters)
    data = [{"section": section["title"]} for section in sections]
    from beeone_app.administration.report import report_structure

    columns, data = report_structure.apply_list(REPORT, get_report_structure(filters), columns, data)
    message = "<br>".join(frappe.utils.escape_html(line) for line in dossier.build_header(filters))
    message += sections_html(sections)
    return columns, data, message, None, None, sections
