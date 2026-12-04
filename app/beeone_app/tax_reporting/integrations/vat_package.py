"""VAT return XML package: main declaration + appendices D1 / D5 (ZVT-026).

Single source of truth: docs/звітність/декларація-пдв.md (Додатки, XML, Строки) and docs/звітність/xml-формати.md.

Only builds valid XML through the versioned registry of `tax_xml`; it never signs and never submits
(KEP, receipts and the gateway are the pipeline of `e_reporting`). Form versions, XSD names and the
element mapping of the body are data of a confirmed registry release, not code: an unknown, expired or
unconfirmed schema, or a missing mapping, blocks the export (fail-closed). Only D1 and D5 are generated;
other appendices are filled by hand.
"""

import frappe
from frappe import _

from beeone_app.tax_reporting.integrations import tax_xml
from beeone_app.tax_reporting.report.vat_return import vat_return

# Codes of the forms (docs: J0200126 main, J0200526 D1, J0215726 D5 = C_DOC + C_DOC_SUB + C_DOC_VER).
C_DOC_LEGAL, C_DOC_SOLE = "J02", "F02"
C_DOC_SUB = {"main": "001", "D1": "005", "D5": "157"}
APPENDIX_TITLES = {"D1": "Д1", "D5": "Д5"}
BLOCKING_CONTROLS = ("VAT-1", "VAT-2", "VAT-3", "VAT-4", "VAT-7")


def blocking_problems(filters, appendices):
    """Messages of the blocking controls VAT-1/2/3/4/7 for the generated appendices (empty = may be exported)."""
    filters = frappe._dict(filters)
    lines = vat_return.calculate(filters)
    rows = [row for code in ("D1", "D5") for row in appendices.get(code, [])]
    checks = vat_return._appendix_checks(lines, rows)
    # variant «sections only» keeps run_controls off the stored appendix rows: the generated ones are checked above
    checks += vat_return.run_controls({**filters, "variant": vat_return.DEFAULT_PREVIEW})
    return ["{} — {}".format(c["check_code"], c["message"]) for c in checks
            if c["check_code"] in BLOCKING_CONTROLS and c["result"] == vat_return.ERROR]


def _body(map_, values_by_key, what):
    """DECLARBODY pairs by the confirmed element map of the registry release: [(element, key), ...]."""
    if not map_:
        raise tax_xml.TaxXmlError(_("Відповідність полів {0} елементам схеми ДПС не підтверджена реєстром схем").format(what))
    return [(element, values_by_key.get(key)) for element, key in map_]


def _appendix_body(map_, rows, what):
    """Body of an appendix: the rows are written one after another, each by the element map of the row."""
    if not map_:
        raise tax_xml.TaxXmlError(_("Відповідність полів {0} елементам схеми ДПС не підтверджена реєстром схем").format(what))
    pairs = []
    for row in rows:
        pairs += [(element, row.get(key)) for element, key in map_]
    return pairs


def main_values(lines):
    """Values of the main declaration by line number: `<line>.base` / `<line>.vat_amount`."""
    values = {}
    for line, amounts in lines.items():
        for key, value in amounts.items():
            if value is not None:
                values["{}.{}".format(line, key)] = value
    return values


def build_package(filters, registry, schema_set, params, body_maps, c_doc_ver, non_payers=()):
    """XML package of the VAT return: [(file_name, bytes), ...], the main file first; all-or-nothing.

    `registry` is a `tax_xml.SchemaRegistry` of confirmed releases, `schema_set` the XSDs by name,
    `params` the DECLAR head parameters (tin, c_reg, c_raj, period_*, fill_date ...) and `body_maps`
    {"main": [(element, "<line>.<base|vat_amount>")], "D1": [(element, row key)], "D5": [...]}
    from the same release. Blocking controls VAT-1/2/3/4/7 stop the export before any XML is made.
    """
    filters = frappe._dict(filters)
    appendices = vat_return.build_appendices(filters, non_payers)
    problems = blocking_problems(filters, appendices)
    if problems:
        raise tax_xml.TaxXmlError(_("The VAT return cannot be submitted: {0}").format("; ".join(problems)))

    legal = frappe.db.get_value("Organization", filters.organization, "legal_entity_kind") == "legal_entity"
    c_doc = C_DOC_LEGAL if legal else C_DOC_SOLE
    lines = vat_return.calculate(filters)
    main = {
        "c_doc": c_doc, "c_doc_sub": C_DOC_SUB["main"], "c_doc_ver": c_doc_ver, "params": params,
        "body": _body(body_maps.get("main"), main_values(lines), _("декларації")),
    }
    attachments = []
    for code in ("D1", "D5"):
        rows = appendices.get(code)
        if not rows:
            continue
        attachments.append({
            "c_doc": c_doc, "c_doc_sub": C_DOC_SUB[code], "c_doc_ver": c_doc_ver, "title": APPENDIX_TITLES[code],
            "body": _appendix_body(body_maps.get(code), rows, _("додатка {0}").format(APPENDIX_TITLES[code])),
        })
    return tax_xml.export_package(registry, main, attachments, schema_set)
