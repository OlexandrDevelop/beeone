# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Медове стикування» of the regulated reports (docs/звітність/медове-стикування.md, «Протокол конектора v1.1»).

The fields of a blank of M.E.Doc are not the elements of the XML of ДПС, and M.E.Doc has no import of an XML through
COM. HiveFirm Конектор learns a blank once (`/v1/calibrate`): it fills every field of a temporary document with a
marker, saves it and reads the XML of ДПС of that document from M.E.Doc (`GetDocSign(…, 1)`). `match` finds the
markers in the elements and keeps «element → data set + field» as «MEDoc Form Map» of the blank. A report is then
put into M.E.Doc as the steps of the fields from the same XML files as «Зберегти XML» (`xml_export.report_packages`):
the main form and its appendices as one packet of M.E.Doc (`parent`).
"""

import base64
import datetime
import json

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from beeone_app.tax_reporting.medoc_docking import date_value, medoc_id, num

FORM_MAP = "MEDoc Form Map"
REPORT = "Regulated Report"
# PERIOD_TYPE of ДПС → ZPeriodTypEnum of M.E.Doc
PERIOD_TYPES = {1: 0, 2: 10, 3: 20, 4: 25, 5: 30}
MARK, ROW2, DATE0 = 900000, 50000, datetime.date(2001, 1, 1)


class MissingForms(frappe.ValidationError):
    pass


# ---------------------------------------------------------------- the XML


def read_xml(data):
    """(head, [(tag, rownum|None, text)]) of a DECLAR: the elements of DECLARBODY in the order of the file."""
    from lxml import etree

    root = etree.fromstring(data)
    head = {el.tag: (el.text or "").strip() for el in root.find("DECLARHEAD")}
    body = []
    for el in root.find("DECLARBODY"):
        if el.get("{http://www.w3.org/2001/XMLSchema-instance}nil") == "true":
            continue
        rownum = el.get("ROWNUM")
        body.append((el.tag, cint(rownum) if rownum is not None else None, (el.text or "").strip()))
    return head, body


def blank_of(head):
    return f"{head['C_DOC']}{head['C_DOC_SUB']}{cint(head['C_DOC_VER']):02d}"


def period_of(head):
    """(PDate, period type of M.E.Doc): the first day of the last month of the period (01.03, 01.06 … for a quarter)."""
    return (f"{head['PERIOD_YEAR']}-{cint(head['PERIOD_MONTH']):02d}-01",
            PERIOD_TYPES.get(cint(head.get("PERIOD_TYPE")), 0))


# ---------------------------------------------------------------- learning a blank


def _marker_keys(field):
    """The texts the marker of a field can have in the XML: 900012 / 900012.00 / Z12 / 13012001 (ddmmyyyy)."""
    kind, marker = field.get("kind"), str(field.get("marker") or "")
    if kind == "number":
        return {str(cint(float(marker)))}
    if kind == "date":
        day = datetime.date.fromisoformat(marker[:10]) if "-" in marker[:10] else None
        return {day.strftime("%d%m%Y")} if day else {marker}
    return {marker.strip().upper()} if marker else set()


def match(fields, xml):
    """{"map": {tag: {dataset, field, kind, table}}, "unmatched": [tags]} of one calibration of a blank.

    `fields` — the answer of /v1/calibrate: [{dataset, name, marker, kind, row}]; `xml` — the XML of ДПС of the
    temporary document. A number is compared as an integer (900012.00 = 900012), a string without case, a date as
    ddmmyyyy; an element left without a marker takes the field of the same name (HZ, HZN, HZU … of M.E.Doc)."""
    by_text = {}
    for field in fields:
        for key in _marker_keys(field):
            by_text.setdefault(key, field)
    _head, body = read_xml(xml)
    found, unmatched = {}, []
    names = {(f.get("dataset") or "", f["name"].upper()): f for f in fields}
    for tag, rownum, text in body:
        field = by_text.get(text.upper())
        probe = text.replace(",", ".")
        if field is None and probe and probe.replace(".", "", 1).isdigit():
            field = by_text.get(str(int(float(probe))))
        if field is None:
            same = names.get(("", tag.upper()))
            if same and rownum is None and tag not in found:
                found[tag] = {"dataset": "", "field": same["name"], "kind": same.get("kind") or "", "table": False}
            elif tag not in found:
                unmatched.append(tag)
            continue
        if tag in found:
            continue
        found[tag] = {"dataset": field.get("dataset") or "", "field": field["name"], "kind": field.get("kind") or "",
                      "table": rownum is not None}
    return {"map": found, "unmatched": sorted(set(unmatched) - set(found))}


@frappe.whitelist(methods=["POST"])
def save_calibration(blank, result, medoc_version=None):
    """The answer of /v1/calibrate → «MEDoc Form Map» of the blank: {blank, fields, unmatched}."""
    result = frappe.parse_json(result) if isinstance(result, str) else result
    if not result or not result.get("ok"):
        frappe.throw(_("M.E.Doc не дав налаштувати форму {0}: {1}").format(blank, (result or {}).get("message") or ""))
    xml = base64.b64decode(result.get("xml") or "")
    if not xml:
        frappe.throw(_("M.E.Doc не повернув XML форми {0}").format(blank))
    learned = match(result.get("fields") or [], xml)
    if not learned["map"]:
        frappe.throw(_("Не вдалося зіставити поля форми {0} з XML ДПС").format(blank))
    doc = frappe.get_doc(FORM_MAP, blank) if frappe.db.exists(FORM_MAP, blank) else frappe.new_doc(FORM_MAP)
    doc.blank = blank
    doc.calibrated_at = now_datetime()
    doc.calibrated_by = frappe.session.user
    doc.medoc_version = medoc_version or ""
    doc.fields_count = len(result.get("fields") or [])
    doc.matched_count = len(learned["map"])
    doc.mapping = json.dumps(learned["map"], ensure_ascii=False, sort_keys=True)
    doc.unmatched = "\n".join(learned["unmatched"])
    doc.flags.ignore_permissions = True
    doc.save()
    return {"blank": blank, "fields": doc.fields_count, "matched": doc.matched_count,
            "unmatched": learned["unmatched"]}


def form_map(blank):
    raw = frappe.db.get_value(FORM_MAP, blank, "mapping")
    return json.loads(raw) if raw else None


# ---------------------------------------------------------------- the payloads of a report


def _value(kind, text):
    """The text of an element as the value of its field: by the kind the connector saw, else a number when it is one."""
    if text == "":
        return ""
    if kind == "date":
        return date_value(text) or text
    if kind == "number":
        return num(text)
    if kind == "string":
        return text
    probe = text.replace(",", ".").lstrip("-")
    return num(text) if probe.replace(".", "", 1).isdigit() else text


def steps_of(mapping, body):
    """The steps of one file: the header, every table by ROWNUM, the header again (the totals over the tables)."""
    header, tables = {}, {}
    for tag, rownum, text in body:
        target = mapping.get(tag)
        if not target:
            continue
        value = _value(target.get("kind") or "", text)
        if rownum is None and not target.get("table"):
            header[target["field"]] = value
        else:
            dataset = target.get("dataset") or "TAB1"
            tables.setdefault(dataset, {}).setdefault(rownum or 1, {})[target["field"]] = value
    steps = [{"dataset": "", "rows": [header]}]
    for dataset in sorted(tables, key=lambda d: (len(d), d)):
        rows = tables[dataset]
        steps.append({"dataset": dataset, "rows": [rows[k] for k in sorted(rows)]})
    if len(steps) > 1:
        steps.append({"dataset": "", "rows": [header]})
    return steps


def report_payloads(name):
    """[{doctype, name, id, blank, period, period_type, parent, edrpou, steps, file}] of a report: the main form of
    each package first, its appendices after it with `parent`. MissingForms lists the blanks M.E.Doc has not taught."""
    from beeone_app.tax_reporting import medoc_export, xml_export

    if frappe.db.get_value(REPORT, name, "report_kind") not in medoc_export.xml_kinds():
        raise medoc_export.MedocExportError(_("Для виду цього звіту XML ДПС не формується"))
    out, missing = [], {}
    for index, package in enumerate(xml_export.report_packages(name)):
        parent = None
        for file_name, data in package:
            medoc_export.check_xsd(file_name, data)
            head, body = read_xml(data)
            blank = blank_of(head)
            period, period_type = period_of(head)
            mapping = form_map(blank)
            if mapping is None:
                missing[blank] = {"blank": blank, "period": period, "period_type": period_type, "kind": "report"}
                continue
            doc_id = medoc_id(REPORT, f"{name}/{index}/{blank}")
            out.append({"doctype": REPORT, "name": name, "id": doc_id, "blank": blank, "period": period,
                        "period_type": period_type, "kind": "report", "parent": parent,
                        "edrpou": head.get("TIN"), "file": file_name, "steps": steps_of(mapping, body)})
            parent = parent or doc_id
    if missing:
        raise MissingForms(json.dumps(list(missing.values())))
    return out
