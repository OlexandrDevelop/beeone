# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""DPS XML export: versioned XSD registry, DECLAR assembly, XSD validation (ZVT-028).

Single source of truth: docs/звітність/xml-формати.md

The module never guesses a schema. A profile (C_DOC, C_DOC_SUB, C_DOC_VER) is
accepted only from an explicit registry entry with a version, evidence and a
validity period; the XSD itself comes from the schema set supplied by the
caller. Official XSD must be re-checked against the DPS site before production.
"""

import datetime
import re
from decimal import ROUND_HALF_UP, Decimal

try:
    import frappe
    from frappe import _

    _BaseError = frappe.ValidationError
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg
    _BaseError = ValueError

ENCODING = "windows-1251"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
SOFTWARE_NAME = "HiveFirm"

# C_DOC_TYPE: 0 reporting, 1 new reporting, 2 refining.
DOC_TYPES = (0, 1, 2)
STAN_ACTIVE = 1

# Characters forbidden in XML 1.0 are dropped (xml_text).
_INVALID_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿\ud800-\udfff]")
_NUMBER_RE = re.compile(r"^-?\d+(\.\d+)?$")


class TaxXmlError(_BaseError):
    """Export is blocked; no signable XML is produced."""


class SchemaProfile:
    """One confirmed registry entry: form code -> XSD, valid for a period."""

    def __init__(self, c_doc, c_doc_sub, c_doc_ver, xsd_name, valid_from,
                 valid_to=None, version=None, evidence=None):
        self.c_doc = c_doc
        self.c_doc_sub = c_doc_sub
        self.c_doc_ver = c_doc_ver
        self.xsd_name = xsd_name
        self.valid_from = valid_from
        self.valid_to = valid_to
        self.version = version
        self.evidence = evidence

    @property
    def key(self):
        return (self.c_doc, self.c_doc_sub, self.c_doc_ver)


class SchemaRegistry:
    """Versioned registry. Only an administrator release adds entries (add_release)."""

    def __init__(self, profiles=None):
        self._profiles = []
        for profile in profiles or ():
            self.add_release(profile)

    def add_release(self, profile):
        """Controlled release: version and evidence are mandatory, no silent defaults."""
        if not (profile.version and str(profile.version).strip()):
            raise TaxXmlError(_("Для релізу схеми ДПС {0} потрібна версія").format(profile.xsd_name))
        if not (profile.evidence and str(profile.evidence).strip()):
            raise TaxXmlError(_("Для релізу схеми ДПС {0} потрібне підтвердження (evidence)").format(profile.xsd_name))
        if not profile.xsd_name or not profile.valid_from:
            raise TaxXmlError(_("Реліз схеми ДПС потребує імені XSD і дати початку дії"))
        self._profiles.append(profile)

    def resolve(self, c_doc, c_doc_sub, c_doc_ver, on_date):
        """Return the profile valid on `on_date`; unknown/expired profile blocks export."""
        on_date = _as_date(on_date)
        key = (c_doc, c_doc_sub, c_doc_ver)
        candidates = [p for p in self._profiles if p.key == key]
        if not candidates:
            raise TaxXmlError(
                _("Версія форми ДПС {0}/{1}/{2} не підтверджена реєстром схем").format(*key)
            )
        for profile in candidates:
            if _as_date(profile.valid_from) <= on_date and (
                not profile.valid_to or on_date <= _as_date(profile.valid_to)
            ):
                return profile
        raise TaxXmlError(
            _("Версія форми ДПС {0}/{1}/{2} не чинна на {3}").format(*key, on_date.isoformat())
        )


def _today():
    """Today in the time zone of the site (the server clock is UTC: «today» of Kyiv began 2–3 hours earlier)."""
    if frappe is not None:
        from frappe.utils import getdate, nowdate

        return getdate(nowdate())
    return datetime.date.today()


def _as_date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    return datetime.date.fromisoformat(str(value)[:10])


def xml_text(value):
    """String with characters invalid in XML removed; None -> ''."""
    if value is None:
        return ""
    return _INVALID_XML.sub("", str(value))


def format_decimal(value):
    """Money/amount in schema form: dot, exactly 2 places, half-up rounding."""
    if value is None or value == "":
        raise TaxXmlError(_("Порожнє число не можна форматувати"))
    text = str(value).strip().replace(",", ".")
    if not _NUMBER_RE.match(text):
        raise TaxXmlError(_("Некоректне число: {0}").format(xml_text(value)))
    return format(Decimal(text).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


def format_date(value):
    """ДДММРРРР."""
    return _as_date(value).strftime("%d%m%Y")


def normalize_tin(tin):
    tin = re.sub(r"\s", "", str(tin or ""))
    if not tin.isdigit() or len(tin) not in (8, 9, 10):
        raise TaxXmlError(_("Не заповнено ЄДРПОУ / РНОКПП організації"))
    return tin


def load_schema(xsd_name, schema_set):
    """Parse the XSD from the application's schema set; absent -> block export."""
    from lxml import etree

    data = schema_set.get(xsd_name) if schema_set else None
    if not data:
        raise TaxXmlError(_("Схему ДПС {0} відсутня").format(xsd_name))
    if isinstance(data, str):
        data = data.encode("utf-8")
    try:
        return etree.XMLSchema(etree.fromstring(data))
    except etree.XMLSyntaxError as exc:
        raise TaxXmlError(_("Схему ДПС {0} пошкоджено: {1}").format(xsd_name, exc))
    except etree.XMLSchemaParseError as exc:
        raise TaxXmlError(_("Схему ДПС {0} пошкоджено: {1}").format(xsd_name, exc))


def validate_xsd(root, xsd_name, schema_set):
    """Real XSD validation; any error blocks the export."""
    schema = load_schema(xsd_name, schema_set)
    if not schema.validate(root):
        error = schema.error_log.last_error
        place = f" (рядок {error.line})" if error is not None and error.line else ""
        detail = error.message if error is not None else ""
        raise TaxXmlError(_("XML не відповідає схемі ДПС {0}: {1}{2}").format(xsd_name, detail, place))


def _add(parent, tag, text):
    from lxml import etree

    el = etree.SubElement(parent, tag)
    el.text = xml_text(text)
    return el


def _body_element(body, name, value):
    from lxml import etree

    el = etree.SubElement(body, name)
    if value is None or value == "":
        el.set(f"{{{XSI_NS}}}nil", "true")
    return el


def build_body(body, values):
    """DECLARBODY from `values`: {element_name: value}.

    Element names come from the kind's XSD (R<row>G<col> etc.), never invented here.
    Decimal/int/float values are written as 0.00; None/'' as xsi:nil; text is cleaned.
    Pass amounts as Decimal/number; strings stay text. Order of `values` is the XSD order.
    """
    pairs = values.items() if hasattr(values, "items") else values
    for name, value in pairs:
        el = _body_element(body, name, value)
        if value is None or value == "":
            continue
        if isinstance(value, (Decimal, float, int)) and not isinstance(value, bool):
            el.text = format_decimal(value)
        else:
            el.text = xml_text(value)


def _head_values(head, profile, params, linked=None):
    from lxml import etree

    doc_type = params.get("c_doc_type", 0)
    if doc_type not in DOC_TYPES:
        raise TaxXmlError(_("Некоректний тип документа C_DOC_TYPE: {0}").format(doc_type))
    items = [
        ("TIN", normalize_tin(params.get("tin"))),
        ("C_DOC", profile.c_doc),
        ("C_DOC_SUB", profile.c_doc_sub),
        ("C_DOC_VER", profile.c_doc_ver),
        ("C_DOC_TYPE", doc_type),
        ("C_DOC_CNT", int(params.get("c_doc_cnt", 1))),
        ("C_REG", params["c_reg"]),
        ("C_RAJ", params["c_raj"]),
        ("PERIOD_MONTH", params["period_month"]),
        ("PERIOD_TYPE", params["period_type"]),
        ("PERIOD_YEAR", params["period_year"]),
        ("C_DOC_STAN", STAN_ACTIVE),
        ("D_FILL", format_date(params["fill_date"])),
        ("SOFTWARE", params.get("software") or SOFTWARE_NAME),
    ]
    for tag, value in items:
        _add(head, tag, value)
    if linked:
        linked_el = etree.SubElement(head, "LINKED_DOCS")
        for number, item in enumerate(linked, 1):
            doc = etree.SubElement(linked_el, "DOC")
            doc.set("NUM", str(number))
            doc.set("TYPE", str(item["profile"].c_doc))
            for tag, value in (
                ("C_DOC", item["profile"].c_doc),
                ("C_DOC_SUB", item["profile"].c_doc_sub),
                ("C_DOC_VER", item["profile"].c_doc_ver),
                ("C_DOC_TYPE", item.get("c_doc_type", doc_type)),
                ("C_DOC_CNT", item.get("c_doc_cnt", params.get("c_doc_cnt", 1))),
                ("C_DOC_STAN", STAN_ACTIVE),
                ("FILENAME", item["file_name"]),
            ):
                _add(doc, tag, value)


def file_name(profile, params):
    """<орган 4><TIN 10><J|F><форма 2><підтип 3><версія 2><стан 1><тип 2><номер 7><тип періоду 1><місяць 2><рік 4><орган 4>.xml"""
    c_doc = str(profile.c_doc)
    if not re.fullmatch(r"[JF]\d{2}", c_doc):
        raise TaxXmlError(_("Некоректний C_DOC {0}").format(c_doc))
    if not re.fullmatch(r"\d{3}", str(profile.c_doc_sub)) or not re.fullmatch(r"\d{2}", str(profile.c_doc_ver)):
        raise TaxXmlError(_("Некоректний C_DOC_SUB / C_DOC_VER: {0}/{1}").format(profile.c_doc_sub, profile.c_doc_ver))
    organ = f"{int(params['c_reg']):02d}{int(params['c_raj']):02d}"
    number = int(params.get("doc_number", params.get("c_doc_cnt", 1)))
    return "".join((
        organ,
        normalize_tin(params.get("tin")).zfill(10),
        c_doc[0], c_doc[1:3], str(profile.c_doc_sub), str(profile.c_doc_ver),
        str(STAN_ACTIVE),
        f"{int(params.get('c_doc_type', 0)):02d}",
        f"{number:07d}",
        str(int(params["period_type"])),
        f"{int(params['period_month']):02d}",
        f"{int(params['period_year']):04d}",
        organ,
    )) + ".xml"


def _build_document(profile, params, body_values, schema_set, linked=None, name=None):
    """Build, validate against XSD, encode. Returns (name, bytes). Nothing is written."""
    from lxml import etree

    root = etree.Element("DECLAR", nsmap={"xsi": XSI_NS})
    root.set(f"{{{XSI_NS}}}noNamespaceSchemaLocation", profile.xsd_name)
    head = etree.SubElement(root, "DECLARHEAD")
    _head_values(head, profile, params, linked)
    build_body(etree.SubElement(root, "DECLARBODY"), body_values)
    validate_xsd(root, profile.xsd_name, schema_set)
    data = etree.tostring(root, xml_declaration=True, encoding=ENCODING, pretty_print=True)
    try:
        etree.fromstring(data)
    except etree.XMLSyntaxError as exc:
        raise TaxXmlError(_("XML не відповідає схемі ДПС {0}: {1}").format(profile.xsd_name, exc))
    return name or file_name(profile, params), data


def export_document(registry, document, schema_set):
    """Export one DECLAR. `document` keys: c_doc, c_doc_sub, c_doc_ver, params, body.

    Returns (file_name, bytes). Raises TaxXmlError; then no file is produced.
    """
    params = document["params"]
    if _as_date(params["fill_date"]) > _today():
        raise TaxXmlError(_("Дата заповнення не може бути в майбутньому"))
    profile = registry.resolve(
        document["c_doc"], document["c_doc_sub"], document["c_doc_ver"], params["fill_date"]
    )
    return _build_document(profile, params, document["body"], schema_set)


def export_package(registry, main, appendices, schema_set):
    """Main DECLAR plus appendices as one linked package.

    Every appendix must be filled ("Додаток „{д}“ не заповнено"). Appendix files are
    built first so their names go to LINKED_DOCS/FILENAME of the main file.
    Returns [(file_name, bytes), ...] with the main file first; all-or-nothing.
    """
    main_params = main["params"]
    if _as_date(main_params["fill_date"]) > _today():
        raise TaxXmlError(_("Дата заповнення не може бути в майбутньому"))
    built, linked = [], []
    for appendix in appendices:
        if not appendix.get("body"):
            raise TaxXmlError(_("Додаток „{0}“ не заповнено").format(appendix.get("title") or appendix["c_doc_sub"]))
        params = {**main_params, **appendix.get("params", {})}
        profile = registry.resolve(
            appendix["c_doc"], appendix["c_doc_sub"], appendix["c_doc_ver"], params["fill_date"]
        )
        name, data = _build_document(profile, params, appendix["body"], schema_set)
        built.append((name, data))
        linked.append({"profile": profile, "file_name": name, "c_doc_type": params.get("c_doc_type", 0),
                       "c_doc_cnt": params.get("c_doc_cnt", 1)})
    profile = registry.resolve(main["c_doc"], main["c_doc_sub"], main["c_doc_ver"], main_params["fill_date"])
    main_name, main_data = _build_document(profile, main_params, main["body"], schema_set, linked=linked)
    return [(main_name, main_data)] + built
