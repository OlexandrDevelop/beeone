# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of the regulated reports for ДПС (docs/звітність/xml-формати.md): driven by the official XSD.

The XSD of a form (tax_reporting/xsd, the package «СКЗ» of ДПС) gives the order, the types and the cardinality of the
elements of DECLARHEAD and DECLARBODY; a form module gives only the values: `{element: value}` for a plain element and
`{element: {rownum: value}}` (or a list, rownum from 1) for a column of a table (`ROWNUM`). Nothing is guessed:

- an element unknown to the XSD is an error (a wrong mapping is found at once);
- a number is written with the fraction digits of its type, a date as ДДММРРРР, True as 1;
- an empty optional element is left out, an empty required one is `xsi:nil` when the XSD allows it;
- the built document is validated by the XSD, an error blocks the export.

`report_files(name)` — the files of a Regulated Report: the main form first, then its appendices, linked by
LINKED_DOCS / FILENAME as ДПС wants a package (each file is sent in the same request to the Electronic Cabinet).
A form module is `beeone_app.tax_reporting.xml_forms.<report kind>` with `documents(doc) -> [Document]`.
"""

import datetime
import os
import re
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting.integrations import tax_xml

XS = "http://www.w3.org/2001/XMLSchema"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
ENCODING = "windows-1251"
SOFTWARE = "HiveFirm"
# PERIOD_TYPE: 1 month, 2 quarter, 3 half a year, 4 nine months, 5 year
PERIOD_TYPES = {"month": 1, "quarter": 2, "half_year": 3, "nine_months": 4, "year": 5}
DOC_TYPES = {"original": 0, "new_original": 1, "correcting": 2}


class XmlExportError(frappe.ValidationError):
    """The XML is not produced; the message names the form and the element."""


def xsd_dir() -> str:
    return os.path.join(frappe.get_app_path("beeone_app"), "tax_reporting", "xsd")


def xsd_path(name) -> str:
    path = os.path.join(xsd_dir(), name)
    if not os.path.isfile(path):
        raise XmlExportError(_("Схеми ДПС {0} немає в HiveFirm").format(name))
    return path


# ---------------------------------------------------------------- the XSD


class Element:
    __slots__ = ("name", "type", "required", "nillable", "table", "children", "fixed", "attributes")

    def __init__(self, name, type_, required, nillable, table, children=None, fixed=None, attributes=()):
        self.name, self.type, self.required, self.nillable = name, type_, required, nillable
        self.table, self.children, self.fixed, self.attributes = table, children, fixed, tuple(attributes)


class Schema:
    """The structure of one XSD with its includes: the head, the body, the simple types (fraction digits)."""

    def __init__(self, name):
        from lxml import etree

        self.name = name
        self.types = {}  # simple type -> (base, fraction digits)
        self.complex = {}
        self.attributes = {}  # complex type -> attribute names
        self._read(xsd_path(name), set())
        root = etree.parse(xsd_path(name)).getroot()
        declar = root.find(f"{{{XS}}}element[@name='DECLAR']")
        content = self.complex.get(declar.get("type")) if declar.get("type") else declar
        self.head = self.body = None
        for element in content.iter(f"{{{XS}}}element"):
            if element.get("name") == "DECLARHEAD":
                self.head = self._sequence(element.get("type"), element)
            elif element.get("name") == "DECLARBODY":
                self.body = self._sequence(element.get("type"), element)
        self.validator = etree.XMLSchema(etree.parse(xsd_path(name)))

    def _read(self, path, seen):
        from lxml import etree

        if path in seen:
            return
        seen.add(path)
        root = etree.parse(path).getroot()
        for include in root.findall(f"{{{XS}}}include"):
            self._read(os.path.join(os.path.dirname(path), include.get("schemaLocation")), seen)
        for simple in root.findall(f"{{{XS}}}simpleType"):
            restriction = simple.find(f"{{{XS}}}restriction")
            digits = restriction.find(f"{{{XS}}}fractionDigits") if restriction is not None else None
            pattern = restriction.find(f"{{{XS}}}pattern") if restriction is not None else None
            self.types[simple.get("name")] = (
                restriction.get("base") if restriction is not None else None,
                int(digits.get("value")) if digits is not None else _pattern_digits(simple.get("name"), pattern),
            )
        for complex_ in root.findall(f"{{{XS}}}complexType"):
            self.complex[complex_.get("name")] = complex_

    def _sequence(self, type_name, element):
        node = self.complex.get(type_name) if type_name else element.find(f"{{{XS}}}complexType")
        if node is None:
            return []
        out = []
        for child in node.iter(f"{{{XS}}}element"):
            # only the direct elements of this type (not of a nested anonymous type)
            parent = child.getparent()
            while parent is not None and parent.tag != f"{{{XS}}}complexType":
                parent = parent.getparent()
            if parent is not node:
                continue
            nested, attributes = None, ()
            anonymous = child.find(f"{{{XS}}}complexType")
            if anonymous is not None and child.get("type") is None:
                nested = self._sequence(None, child)
                attributes = [a.get("name") for a in anonymous.iter(f"{{{XS}}}attribute") if a.get("name") != "ROWNUM"]
            # an element of a choice (HZ / HZN / HZU …) is required only as one of the choice: the XSD check decides
            in_choice = any(a.tag == f"{{{XS}}}choice" for a in _between(child, node))
            out.append(Element(
                child.get("name"), child.get("type"), child.get("minOccurs", "1") != "0" and not in_choice,
                child.get("nillable") == "true", child.get("maxOccurs") not in (None, "1"), nested, child.get("fixed"),
                attributes,
            ))
        return out

    def digits(self, type_name):
        """The fraction digits of a simple type (through its bases), None for a non decimal."""
        seen = 0
        while type_name and seen < 10:
            if type_name in self.complex:
                # a column of a table: simpleContent / extension of a simple type with the ROWNUM attribute
                extension = self.complex[type_name].find(f".//{{{XS}}}extension")
                type_name = extension.get("base") if extension is not None else None
                seen += 1
                continue
            base, digits = self.types.get(type_name, (None, None))
            if digits is not None:
                return digits
            if type_name in ("xs:decimal", "decimal"):
                return 2
            if type_name in ("xs:integer", "xs:int", "xs:nonNegativeInteger", "xs:long"):
                return 0
            type_name = base
            seen += 1
        return None


def _pattern_digits(name, pattern):
    """The fraction digits of a type of ДПС given by its name (DGdecimal2) or its pattern (`\\.[0-9]{2}`)."""
    found = re.fullmatch(r"DGdecimal(\d)(?:_P)?", name or "")
    if found:
        return int(found.group(1))
    text = pattern.get("value") if pattern is not None else ""
    found = re.search(r"\\\.\[0-9\]\{(\d)\}", text or "")
    if found:
        return int(found.group(1))
    if re.search(r"\\\.0\{1,2\}", text or ""):
        return 0
    return None


def _between(child, node):
    """The XSD nodes between an element and its complex type."""
    out, parent = [], child.getparent()
    while parent is not None and parent is not node:
        out.append(parent)
        parent = parent.getparent()
    return out


@lru_cache(maxsize=64)
def schema(name) -> Schema:
    return Schema(name)


# ---------------------------------------------------------------- the values


def _text(schema_, element, value):
    if isinstance(value, bool):
        return "1" if value else None
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.strftime("%d%m%Y")
    if isinstance(value, (int, float, Decimal)):
        digits = schema_.digits(element.type)
        if digits is None:
            return str(value)
        amount = Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
        return f"{amount:.{digits}f}"
    text = tax_xml.xml_text(value)
    return text if text != "" else None


def _rows(value):
    if isinstance(value, dict):
        return sorted((int(k), v) for k, v in value.items())
    return list(enumerate(value, start=1))


def _fill(schema_, parent, elements, values, what, attributes=()):
    from lxml import etree

    for attribute in attributes:
        if values.get(attribute) not in (None, ""):
            parent.set(attribute, str(values[attribute]))
    values = {k: v for k, v in values.items() if k not in attributes}
    known = {e.name for e in elements}
    unknown = sorted(set(values) - known)
    if unknown:
        raise XmlExportError(_("Форма {0}: елементів {1} немає в схемі {2}").format(what, ", ".join(unknown), schema_.name))
    for element in elements:
        value = values.get(element.name, element.fixed)
        if element.children is not None:
            if value:
                for item in value if isinstance(value, list) else [value]:
                    node = etree.SubElement(parent, element.name)
                    _fill(schema_, node, element.children, item, what, element.attributes)
            elif element.required:
                etree.SubElement(parent, element.name).set(f"{{{XSI}}}nil", "true")
            continue
        if element.table:
            for rownum, cell in _rows(value or {}):
                text = _text(schema_, element, cell)
                if text is None:
                    continue
                node = etree.SubElement(parent, element.name)
                node.set("ROWNUM", str(rownum))
                node.text = text
            continue
        text = None if value is None else _text(schema_, element, value)
        if text is None:
            if element.required:
                node = etree.SubElement(parent, element.name)
                if not element.nillable:
                    raise XmlExportError(_("Форма {0}: не заповнено обов'язковий елемент {1}").format(what, element.name))
                node.set(f"{{{XSI}}}nil", "true")
            continue
        etree.SubElement(parent, element.name).text = text


def build(xsd_name, head, body, what=None) -> bytes:
    """The DECLAR of the XSD from the values of the head and the body; validated, windows-1251."""
    from lxml import etree

    schema_ = schema(xsd_name)
    what = what or xsd_name
    root = etree.Element("DECLAR", nsmap={"xsi": XSI})
    root.set(f"{{{XSI}}}noNamespaceSchemaLocation", xsd_name)
    # the head is generic: a value the head of this XSD has no element for is dropped (the forms of Держстат have no
    # C_STI_ORIG / LINKED_DOCS); a fixed value of the XSD (C_DOC_VER «8», not «08») wins
    names = {e.name: e for e in schema_.head}
    head = {k: (names[k].fixed if names[k].fixed is not None else v) for k, v in head.items() if k in names}
    _fill(schema_, etree.SubElement(root, "DECLARHEAD"), schema_.head, head, what)
    _fill(schema_, etree.SubElement(root, "DECLARBODY"), schema_.body, body, what)
    if not schema_.validator.validate(root):
        error = schema_.validator.error_log.last_error
        raise XmlExportError(_("XML форми {0} не відповідає схемі ДПС {1}: {2}").format(
            what, xsd_name, re.sub(r"^.*?ERROR:SCHEMASV:\w+: ", "", str(error))))
    return etree.tostring(root, xml_declaration=True, encoding=ENCODING, pretty_print=True)


def parse(data: bytes) -> tuple[str, dict, dict]:
    """(xsd name, head values, body values) of a DECLAR — the inverse of `build` (texts as they are)."""
    from lxml import etree

    root = etree.fromstring(data)
    name = root.get(f"{{{XSI}}}noNamespaceSchemaLocation")

    def read(node):
        out = {k: v for k, v in node.attrib.items() if not k.startswith("{")}
        for child in node:
            if not isinstance(child.tag, str):
                continue
            if len(child):
                out.setdefault(child.tag, []).append(read(child))
            elif child.get("ROWNUM"):
                out.setdefault(child.tag, {})[int(child.get("ROWNUM"))] = child.text or ""
            elif child.get(f"{{{XSI}}}nil") != "true" and (child.text or "") != "":
                out[child.tag] = child.text
        return {k: (v[0] if isinstance(v, list) and len(v) == 1 and k != "DOC" else v) for k, v in out.items()}

    return name, read(root.find("DECLARHEAD")), read(root.find("DECLARBODY"))


# ---------------------------------------------------------------- the documents of a report


class Document:
    """One file of a package: its form (C_DOC / C_DOC_SUB / C_DOC_VER → the XSD) and the values of the body."""

    def __init__(self, c_doc, c_doc_sub, c_doc_ver, body, title=None, c_doc_cnt=1, head=None):
        self.c_doc, self.c_doc_sub, self.c_doc_ver = c_doc, c_doc_sub, c_doc_ver
        self.body, self.title, self.c_doc_cnt, self.head = body, title, c_doc_cnt, head or {}

    @property
    def xsd(self):
        return f"{self.c_doc}{self.c_doc_sub}{self.c_doc_ver}.xsd"


def organization_code(organization) -> str:
    org = frappe.db.get_value("Organization", organization, ["edrpou", "rnokpp"], as_dict=True) or {}
    return re.sub(r"\D", "", org.get("edrpou") or org.get("rnokpp") or "")


def tax_office(organization) -> str:
    code = frappe.db.get_value("Reporting Setting", {"organization": organization, "disabled": 0}, "tax_office_code")
    if not code or not re.fullmatch(r"\d{4}", code):
        raise XmlExportError(_("У налаштуванні подання не вказано код контролюючого органу (4 цифри)"))
    return code


def period_of(doc) -> dict:
    """PERIOD_TYPE / PERIOD_MONTH / PERIOD_YEAR of a report: the month is the last month of the period."""
    end = getdate(doc.period_to)
    kind = doc.periodicity or "month"
    if kind not in PERIOD_TYPES:
        raise XmlExportError(_("Період звіту {0} не подається в ДПС").format(kind))
    return {"PERIOD_TYPE": PERIOD_TYPES[kind], "PERIOD_MONTH": end.month, "PERIOD_YEAR": end.year}


def head_values(doc, document: Document, fill_date=None, linked=None) -> dict:
    office = tax_office(doc.organization)
    values = {
        "TIN": organization_code(doc.organization),
        "C_DOC": document.c_doc, "C_DOC_SUB": document.c_doc_sub, "C_DOC_VER": document.c_doc_ver,
        "C_DOC_TYPE": DOC_TYPES.get(doc.report_type or "original", 0),
        "C_DOC_CNT": document.c_doc_cnt,
        "C_REG": office[:2], "C_RAJ": office[2:], "C_STI_ORIG": office, "C_DOC_STAN": 1,
        "D_FILL": fill_date or getdate(frappe.utils.nowdate()), "SOFTWARE": SOFTWARE,
        **period_of(doc),
    }
    if linked:
        values["LINKED_DOCS"] = {"DOC": linked}
    values.update(document.head)
    return values


def file_name(doc, document: Document) -> str:
    office = tax_office(doc.organization)
    period = period_of(doc)
    return "".join((
        office, organization_code(doc.organization).zfill(10), document.c_doc, document.c_doc_sub,
        f"{int(document.c_doc_ver):02d}",
        "1", f"{DOC_TYPES.get(doc.report_type or 'original', 0):02d}", f"{int(document.c_doc_cnt):07d}",
        str(period["PERIOD_TYPE"]), f"{period['PERIOD_MONTH']:02d}", f"{period['PERIOD_YEAR']:04d}", office,
    )) + ".xml"


def documents_of(doc) -> list[Document]:
    try:
        module = frappe.get_module(f"beeone_app.tax_reporting.xml_forms.{doc.report_kind}")
    except ImportError:
        raise XmlExportError(_("Формування XML форми «{0}» ще не підтримується").format(doc.report_kind)) from None
    documents = module.documents(doc)
    if not documents:
        raise XmlExportError(_("Звіт не має даних для XML"))
    return documents


def report_files(name, fill_date=None) -> list[tuple[str, bytes]]:
    """[(file name, XML)] of a Regulated Report: the main form first, then the appendices it links."""
    doc = frappe.get_doc("Regulated Report", name) if isinstance(name, str) else name
    # the fill date of the head (D_FILL) for the forms that repeat it in the body (HFILL)
    doc.flags.xml_fill_date = getdate(fill_date) if fill_date else getdate(frappe.utils.nowdate())
    module = frappe.get_module(f"beeone_app.tax_reporting.xml_forms.{doc.report_kind}")
    main, *appendices = documents_of(doc)
    if getattr(module, "separate_katottg", False) and len(appendices) > 0:
        # Local-tax documents are independent declarations by KАТОТТГ. Real-estate pairs are
        # emitted as main + D2 packages; land/transport have one main per territory.
        if doc.report_kind in ("land_tax", "transport_tax"):
            return [(file_name(doc, item), build(item.xsd, head_values(doc, item, fill_date), item.body, item.title or item.xsd))
                    for item in [main, *appendices]]
    built, linked = [], []
    for number, appendix in enumerate(appendices, start=1):
        appendix_name = file_name(doc, appendix)
        data = build(appendix.xsd, head_values(doc, appendix, fill_date), appendix.body, appendix.title or appendix.xsd)
        built.append((appendix_name, data))
        linked.append({
            "NUM": number, "TYPE": 1, "C_DOC": appendix.c_doc, "C_DOC_SUB": appendix.c_doc_sub,
            "C_DOC_VER": str(int(appendix.c_doc_ver)), "C_DOC_TYPE": DOC_TYPES.get(doc.report_type or "original", 0),
            "C_DOC_CNT": appendix.c_doc_cnt, "C_DOC_STAN": 1, "FILENAME": appendix_name,
        })
    main_data = build(main.xsd, head_values(doc, main, fill_date, linked), main.body, main.title or main.xsd)
    return [(file_name(doc, main), main_data), *built]


def report_packages(name, fill_date=None) -> list[list[tuple[str, bytes]]]:
    """The packages of a report, each filed on its own: one, or one per month (the monthly Розрахунок of a quarter)."""
    doc = frappe.get_doc("Regulated Report", name) if isinstance(name, str) else name
    try:
        module = frappe.get_module(f"beeone_app.tax_reporting.xml_forms.{doc.report_kind}")
    except ImportError:
        module = None
    if module is not None and hasattr(module, "month_packages"):
        return module.month_packages(doc, fill_date)
    return [report_files(doc, fill_date)]


@frappe.whitelist()
def download_xml(name):
    """«Сформувати XML»: one file, or a zip of the package(s)."""
    doc = frappe.get_doc("Regulated Report", name)
    doc.check_permission("read")
    files = [item for package in report_packages(doc) for item in package]
    if len(files) == 1:
        frappe.local.response.filename, frappe.local.response.filecontent = files[0]
    else:
        import io
        import zipfile

        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for file_name_, data in files:
                archive.writestr(file_name_, data)
        frappe.local.response.filename = files[0][0].replace(".xml", ".zip")
        frappe.local.response.filecontent = buffer.getvalue()
    frappe.local.response.type = "download"
