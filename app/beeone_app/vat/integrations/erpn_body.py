# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The DECLAR of a tax invoice (J1201016 / F1201016) and of an adjustment calculation (J1201216 / F1201216).

Single source of truth: docs/пдв/податкова-накладна.md and docs/пдв/розрахунок-коригування.md («XML для ЄРПН»),
docs/звітність/xml-формати.md. The XSD files and where they came from: xsd/README.md.

The module maps the fields of BeeOne to the elements of the official schema and builds a signable file:
* `REGISTRY` holds the confirmed schema releases (tax_xml.SchemaProfile with a version, evidence and a validity
  period); the release is resolved on the date of the document;
* the order of the elements is read from the XSD itself (the sequences of DHead and DBody), so the mapping below only
  says which value goes to which element; an element the XSD does not have is an error, never written silently;
* the table of the form is written column by column (`RXXXXG<col> ROWNUM="n"`), as the schema wants;
* the result is validated against the XSD with lxml and encoded in windows-1251; any error blocks the export.

`invoice_document(name)` / `adjustment_document(name)` read the documents from the database and return
(file_name, bytes); `invoice_body` / `adjustment_body` are the pure mappings (plain dicts in, element values out).
"""

import datetime
import re
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

import frappe
from frappe import _
from frappe.utils import today

from beeone_app.tax_reporting.integrations import tax_xml

XSD_DIR = Path(__file__).resolve().parent / "xsd"
XS = "{http://www.w3.org/2001/XMLSchema}"
ENCODING = tax_xml.ENCODING

INVOICE_SUB = "010"
ADJUSTMENT_SUB = "012"
VERSION = "16"
EVIDENCE = (
    "Наказ МФУ № 1307 у редакції наказу № 400 від 09.08.2024 (чинна з 01.10.2024); реєстр форм ДПС 2026-06-29: "
    "J1201016 (J1201116, J1201216) / F1201016; XSD — СКЗ 1.34.0.0, див. vat/integrations/xsd/README.md"
)
VALID_FROM = "2024-10-01"


def _profile(c_doc, c_doc_sub):
    return tax_xml.SchemaProfile(
        c_doc, c_doc_sub, VERSION, f"{c_doc}{c_doc_sub}{VERSION}.xsd", VALID_FROM, version=VERSION, evidence=EVIDENCE
    )


REGISTRY = tax_xml.SchemaRegistry([
    _profile("J12", INVOICE_SUB),
    _profile("F12", INVOICE_SUB),
    _profile("J12", ADJUSTMENT_SUB),
    _profile("F12", ADJUSTMENT_SUB),
])

# The DPS rate codes of the form (column «код ставки», the totals of section А).
RATE_MAIN, RATE_7, RATE_14, RATE_EXPORT_0, RATE_0, RATE_EXEMPT = "20", "7", "14", "901", "902", "903"
TAXABLE_RATES = {Decimal(20): RATE_MAIN, Decimal(7): RATE_7, Decimal(14): RATE_14}

# `no_invoice_reason` -> the DPS «тип причини» (DGPNtypr of common_types.xsd): 02 «Постачання неплатнику податку»,
# 11 «Виписана за щоденними підсумками операцій». «Інше» has no code: the export is blocked (xml-формати.md).
# T-2836, the invoices «на себе»: 04 transfer within the balance for non-production use, 05 liquidation of fixed assets, 12 free supply,
# 13 use not in the business activity, 08 / 09 the purchase for the operations out of the scope / exempt (T-3030), 15 / 16 the excess of the purchase price / the residual value over the price of the supply.
REASON_CODES = {
    "buyer_not_payer": "02", "below_threshold": "02", "retail_fiscal": "11", "own_nonproduction": "04",
    "asset_liquidation": "05", "free_supply": "12", "non_business_use": "13", "below_purchase_price": "15",
    "below_residual_value": "16", "non_object_operations": "08", "exempt_operations": "09",
}
# A tax invoice that is not given to the buyer carries the conventional buyer of Порядок № 1307 (п. 16).
NON_PAYER_NAME = "Неплатник"
NON_PAYER_TIN = "100000000000"
# «Складена на операції, звільнені від оподаткування»
EXEMPT_MARK = "Без ПДВ"

# The DPS codes of the reason of an adjustment (column 2.1): 101 the price, 102 the quantity, 103 a return that
# clears the row.
ADJUST_PRICE, ADJUST_QTY, ADJUST_RETURN = 101, 102, 103

# The totals of section А: rate code -> (base element, VAT element).
INVOICE_TOTALS = {
    RATE_MAIN: ("R01G7", "R03G7"), RATE_7: ("R01G109", "R03G109"), RATE_14: ("R01G14", "R03G14"),
    RATE_EXPORT_0: ("R01G9", None), RATE_0: ("R01G8", None), RATE_EXEMPT: ("R01G10", None),
}
ADJUSTMENT_TOTALS = {
    RATE_MAIN: ("R01G9", "R02G9"), RATE_7: ("R01G111", "R02G111"), RATE_14: ("R01G14", "R03G14"),
    RATE_EXPORT_0: ("R006G03", None), RATE_0: ("R007G03", None), RATE_EXEMPT: ("R01G11", None),
}

# The column «код одиниці виміру» (G105_2S, DGI4lz) takes the four-digit code of ДК 011-96 (КСПОВО). The `code` of a
# UOM in BeeOne is three digits (the codes of the initial set: 796 шт, 166 кг ...), so a four-digit code is taken as
# it is and the initial set is translated; a unit without a known code is written without it (the element is optional).
KSPOVO_CODES = {"796": "2009", "166": "0301", "163": "0303", "168": "0306", "112": "0138", "006": "0101"}

CENT = Decimal("0.01")
# the value of an element written as xsi:nil="true"
NIL = object()
_DKPP = re.compile(r"^\d{2}\.\d{2}(\.\d{1,2})*(-\d{1,2}(\.\d{1,2})*)?$")
_UKTZED = re.compile(r"^(\d{10}|\d{8}|\d{6}|\d{4}|00\d{3}|0)$")


class Money(Decimal):
    """An amount written with exactly two decimals (DGdecimal2 / DGdecimal2_P)."""


class Plain(Decimal):
    """A quantity or a price written without trailing zeros (DGdecimal12_R / DGdecimal6_R)."""


def money(value):
    return Money(Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP))


def plain(value):
    return Plain(Decimal(str(value or 0)))


def _digits(value):
    return re.sub(r"\D", "", str(value or ""))


def _fail(message):
    raise tax_xml.TaxXmlError(message)


# ---------------------------------------------------------------------- the schema


def _xsd_path(xsd_name):
    path = XSD_DIR / xsd_name
    if not path.is_file():
        _fail(_("Схему ДПС {0} відсутня").format(xsd_name))
    return path


@lru_cache(maxsize=None)
def schema(xsd_name):
    """The compiled XSD (it includes common_types.xsd from the same directory)."""
    from lxml import etree

    try:
        return etree.XMLSchema(etree.parse(str(_xsd_path(xsd_name))))
    except (etree.XMLSyntaxError, etree.XMLSchemaParseError) as exc:
        _fail(_("Схему ДПС {0} пошкоджено: {1}").format(xsd_name, exc))


@lru_cache(maxsize=None)
def element_order(xsd_name, type_name):
    """The element names of the sequence of the complex type `type_name` (DHead / DBody), choices flattened."""
    from lxml import etree

    root = etree.parse(str(_xsd_path(xsd_name))).getroot()
    node = root.find(f"{XS}complexType[@name='{type_name}']")
    if node is None:
        _fail(_("Схему ДПС {0} пошкоджено: {1}").format(xsd_name, type_name))
    return tuple(el.get("name") for el in node.iter(f"{XS}element") if _is_top(el, node))


def _is_top(element, type_node):
    """An element of the sequence of the type itself, not of a nested anonymous type (LINKED_DOCS/DOC)."""
    parent = element.getparent()
    while parent is not None and parent is not type_node:
        if parent.tag == f"{XS}complexType":
            return False
        parent = parent.getparent()
    return True


def _text(value):
    if isinstance(value, Money):
        return format(Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP), "f")
    if isinstance(value, Plain):
        text = format(Decimal(value).normalize(), "f")
        return text if text not in ("-0", "") else "0"
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (datetime.date, datetime.datetime)):
        return tax_xml.format_date(value)
    return tax_xml.xml_text(value)


def _empty(value):
    return value is None or value == "" or value is False


def _fill(parent, xsd_name, type_name, values, columns=None):
    """Write `values` ({element: value}) and the table `columns` ({element: [value per row]}) in the XSD order."""
    from lxml import etree

    order = element_order(xsd_name, type_name)
    columns = columns or {}
    unknown = (set(values) | {f"RXXXX{c}" for c in columns}) - set(order)
    if unknown:
        _fail(_("Елементів {0} немає у схемі ДПС {1}").format(", ".join(sorted(unknown)), xsd_name))
    for name in order:
        if name in values:
            value = values[name]
            if value is NIL:
                etree.SubElement(parent, name).set(f"{{{tax_xml.XSI_NS}}}nil", "true")
            elif not _empty(value):
                etree.SubElement(parent, name).text = _text(value)
        elif name.startswith("RXXXX") and name[5:] in columns:
            for rownum, value in enumerate(columns[name[5:]], 1):
                if _empty(value):
                    continue
                cell = etree.SubElement(parent, name)
                cell.set("ROWNUM", str(rownum))
                cell.text = _text(value)


def build(profile, head, body, columns):
    """DECLAR of the release `profile`: validated against its XSD, windows-1251. Returns bytes."""
    from lxml import etree

    root = etree.Element("DECLAR", nsmap={"xsi": tax_xml.XSI_NS})
    root.set(f"{{{tax_xml.XSI_NS}}}noNamespaceSchemaLocation", profile.xsd_name)
    _fill(etree.SubElement(root, "DECLARHEAD"), profile.xsd_name, "DHead", head)
    _fill(etree.SubElement(root, "DECLARBODY"), profile.xsd_name, "DBody", body, columns)
    xsd = schema(profile.xsd_name)
    if not xsd.validate(root):
        error = xsd.error_log.last_error
        place = f" (рядок {error.line})" if error is not None and error.line else ""
        _fail(_("XML не відповідає схемі ДПС {0}: {1}{2}").format(
            profile.xsd_name, error.message if error is not None else "", place))
    data = etree.tostring(root, xml_declaration=True, encoding=ENCODING, pretty_print=True)
    etree.fromstring(data)
    return data


# ---------------------------------------------------------------------- the parties and the head


def tax_office(organization):
    """(C_REG, C_RAJ, C_STI_ORIG) from the code of the tax authority of the Reporting Setting («2650» -> 26, 50, 2650)."""
    code = _digits(frappe.db.get_value(
        "Reporting Setting", {"organization": organization, "disabled": 0}, "tax_office_code"))
    if len(code) != 4:
        _fail(_("Не заповнено код контролюючого органу (4 цифри) в налаштуванні подання звітності організації"))
    return int(code[:2]), int(code[2:]), int(code)


def seller(organization):
    """The seller block: {c_doc, tin, name, ipn, tin_kind}."""
    org = frappe.db.get_value(
        "Organization", organization,
        ["legal_entity_kind", "edrpou", "rnokpp", "vat_number", "full_name", "title"], as_dict=True,
    ) or frappe._dict()
    fop = org.legal_entity_kind == "individual_entrepreneur"
    tin = _digits(org.rnokpp if fop else org.edrpou) or _digits(org.edrpou or org.rnokpp)
    tin = tax_xml.normalize_tin(tin)
    ipn = _digits(org.vat_number)
    if len(ipn) not in (10, 12):
        _fail(_("Не заповнено індивідуальний податковий номер платника ПДВ організації"))
    return frappe._dict(
        c_doc="F12" if fop else "J12", tin=tin, name=(org.full_name or org.title or "").strip(), ipn=ipn,
        tin_kind=2 if fop else 1,
    )


def buyer(invoice, reason_code):
    """The buyer block: {name, ipn, branch, tin, tin_kind}; a document not given to the buyer has the conventional one."""
    if reason_code:
        return frappe._dict(name=NON_PAYER_NAME, ipn=NON_PAYER_TIN, branch=None, tin=None, tin_kind=None)
    ipn = _digits(invoice.get("buyer_tin"))
    if len(ipn) not in (10, 12):
        _fail(_("ІПН покупця має містити 10 або 12 цифр"))
    name = (invoice.get("buyer_name") or "").strip()
    if not name:
        _fail(_("Не заповнено найменування покупця"))
    branch = _digits(invoice.get("buyer_branch"))
    tin, tin_kind = None, None
    if invoice.get("counterparty"):
        party = frappe.db.get_value(
            "Counterparty", invoice.get("counterparty"), ["edrpou", "counterparty_kind"], as_dict=True) or {}
        code = _digits(party.get("edrpou"))
        if 5 <= len(code) <= 10:
            tin, tin_kind = code, 1 if party.get("counterparty_kind") in (None, "", "legal_entity") else 2
    return frappe._dict(name=name, ipn=ipn, branch=int(branch) if branch and int(branch) else None, tin=tin,
                        tin_kind=tin_kind)


def _person(employee=None, person_name=None):
    """(«Власне ім'я ПРІЗВИЩЕ», РНОКПП) of an employee, or the plain name without a code."""
    if employee:
        individual = frappe.db.get_value("Employee", employee, "individual")
        if individual:
            person = frappe.db.get_value(
                "Individual", individual, ["first_name", "last_name", "full_name", "tax_id"], as_dict=True) or {}
            name = " ".join(p for p in (person.get("first_name"), (person.get("last_name") or "").upper()) if p)
            return name or person.get("full_name"), _digits(person.get("tax_id"))
    return person_name, None


def signer(organization, on_date):
    """(HBOS, HKBOS): the person who drew up the document and her РНОКПП.

    The signers of the Reporting Setting (the head first), then the responsible persons of the organization
    («Уповноважена особа з ПДВ», then the head) valid on the date.
    """
    candidates = []
    setting = frappe.db.get_value("Reporting Setting", {"organization": organization, "disabled": 0},
                                  ["name", "certificate_holder", "certificate_code"], as_dict=True)
    if setting:
        rows = frappe.get_all("Reporting Setting Signer", {"parent": setting.name, "parenttype": "Reporting Setting"},
                              ["employee", "role", "certificate_code"], order_by="idx")
        rows.sort(key=lambda r: r.role != "Керівник")
        for row in rows:
            name, code = _person(row.employee)
            candidates.append((name, code or _digits(row.certificate_code)))
    for kind in ("vat_authorized", "head"):
        for row in frappe.get_all(
            "Responsible Person",
            {"organization": organization, "responsible_kind": kind, "valid_from": ["<=", on_date],
             "deletion_mark": 0},
            ["employee", "person_name"], order_by="valid_from desc",
        ):
            candidates.append(_person(row.employee, row.person_name))
    if setting and setting.certificate_holder:
        candidates.append((setting.certificate_holder, _digits(setting.certificate_code)))
    for name, code in candidates:
        if name and code and len(code) in (9, 10):
            return name, code
    _fail(_("Не вказано особу, що склала документ, з її РНОКПП: заповніть підписанта в налаштуванні подання "
            "звітності або відповідальну особу організації з фізичною особою"))


def number_of(value, label):
    """The ordinal number of «<№>/<філія>»."""
    head = str(value or "").split("/", 1)[0].strip()
    if not head.isdigit() or not 1 <= int(head) <= 9999999:
        _fail(_("Некоректний порядковий номер {0}: {1}").format(label, value or ""))
    return int(head)


def head_values(profile, tin, office, number, document_date, fill_date):
    c_reg, c_raj, c_sti = office
    document_date = tax_xml._as_date(document_date)
    return {
        "TIN": tin, "C_DOC": profile.c_doc, "C_DOC_SUB": profile.c_doc_sub, "C_DOC_VER": profile.c_doc_ver,
        "C_DOC_TYPE": 0, "C_DOC_CNT": number, "C_REG": c_reg, "C_RAJ": c_raj,
        "PERIOD_MONTH": document_date.month, "PERIOD_TYPE": 1, "PERIOD_YEAR": document_date.year,
        "C_STI_ORIG": c_sti, "C_DOC_STAN": tax_xml.STAN_ACTIVE, "LINKED_DOCS": NIL,
        "D_FILL": tax_xml._as_date(fill_date), "SOFTWARE": tax_xml.SOFTWARE_NAME,
    }


def head_params(head):
    """The parameters of tax_xml.file_name for a head."""
    return {
        "tin": head["TIN"], "c_reg": head["C_REG"], "c_raj": head["C_RAJ"], "c_doc_type": head["C_DOC_TYPE"],
        "doc_number": head["C_DOC_CNT"], "period_type": head["PERIOD_TYPE"],
        "period_month": head["PERIOD_MONTH"], "period_year": head["PERIOD_YEAR"],
    }


def _party_values(sel, buy):
    return {
        "HNAMESEL": sel.name, "HNAMEBUY": buy.name, "HKSEL": sel.ipn, "HTINSEL": sel.tin, "HKS": sel.tin_kind,
        "HKBUY": buy.ipn, "HFBUY": buy.branch, "HTINBUY": buy.tin, "HKB": buy.tin_kind if buy.tin else None,
    }


# ---------------------------------------------------------------------- the rows


def rate_code(vat_rate):
    """The DPS rate code of a VAT Rate; «Не об'єкт» has no place in the form."""
    from beeone_app.vat.doctype.tax_invoice.tax_invoice import vat_kind_and_percent

    kind, percent = vat_kind_and_percent(vat_rate)
    if kind == "exempt":
        return RATE_EXEMPT
    if kind == "taxable":
        if percent == 0:
            return RATE_0  # the invoice has no sign of an export (901)
        if percent in TAXABLE_RATES:
            return TAXABLE_RATES[percent]
    _fail(_("Ставка ПДВ {0} не має коду ставки ДПС для податкової накладної").format(vat_rate or ""))


def _goods_codes(code):
    """(УКТЗЕД, ДКПП) of the code of a row: a code with dots is a service code."""
    code = (code or "").strip()
    if not code:
        return None, None
    if _DKPP.match(code):
        return None, code
    if _UKTZED.match(code):
        return code, None
    _fail(_("Код УКТЗЕД / послуги {0} не відповідає формату ДПС").format(code))


def _uom(uom):
    if not uom:
        return None, None
    values = frappe.db.get_value("UOM", uom, ["symbol", "uom_name", "code"], as_dict=True) or {}
    code = _digits(values.get("code"))
    code = code if len(code) == 4 else KSPOVO_CODES.get(code)
    return values.get("symbol") or values.get("uom_name") or uom, code


def _benefit(code, row_number):
    code = (code or "").strip()
    if not code:
        return None
    if not code.isdigit() or len(code) > 8:
        _fail(_("Код пільги {0} у рядку {1} не є кодом ДПС").format(code, row_number))
    return int(code)


def _description(row):
    text = (row.get("item_description") or "").strip()
    if not text and row.get("item"):
        text = frappe.db.get_value("Item", row.get("item"), "item_name") or ""
    if not text:
        _fail(_("У рядку {0} не заповнено опис товару / послуги").format(row.get("idx")))
    return text


def _add_totals(totals, code, base, vat):
    acc = totals.setdefault(code, [Decimal(0), Decimal(0)])
    acc[0] += Decimal(str(base or 0))
    acc[1] += Decimal(str(vat or 0))


def _total_values(totals, elements):
    values = {}
    for code, (base, vat) in totals.items():
        base_el, vat_el = elements[code]
        values[base_el] = money(base)
        if vat_el:
            values[vat_el] = money(vat)
    return values


# ---------------------------------------------------------------------- the tax invoice


def reason_code_of(invoice):
    """The DPS «тип причини» of an invoice not given to the buyer, None for an ordinary one."""
    reason = invoice.get("no_invoice_reason")
    if invoice.get("tax_invoice_kind") != "summary" and reason in (None, "", "none"):
        return None
    code = REASON_CODES.get(reason)
    if not code:
        _fail(_("Немає коду ДПС для типу причини: вивантаження заблоковано"))
    return code


def invoice_body(invoice):
    """(body values, table columns, rate codes) of a tax invoice (a dict or a document)."""
    reason = reason_code_of(invoice)
    rows = invoice.get("items") or []
    if not rows:
        _fail(_("У податковій накладній немає рядків"))
    columns = {c: [] for c in ("G3S", "G4", "G33", "G4S", "G105_2S", "G5", "G6", "G008", "G009", "G010", "G11_10")}
    totals, codes = {}, []
    for row in rows:
        code = rate_code(row.get("vat_rate"))
        codes.append(code)
        uktzed, dkpp = _goods_codes(row.get("uktzed_code"))
        unit, unit_code = _uom(row.get("uom"))
        for column, value in (
            ("G3S", _description(row)), ("G4", uktzed), ("G33", dkpp), ("G4S", unit), ("G105_2S", unit_code),
            ("G5", plain(row.get("qty"))), ("G6", plain(money(row.get("price")))), ("G008", code),
            ("G009", _benefit(row.get("exemption_code"), row.get("idx")) if code == RATE_EXEMPT else None),
            ("G010", money(row.get("base"))), ("G11_10", money(row.get("vat_amount"))),
        ):
            columns[column].append(value)
        _add_totals(totals, code, row.get("base"), row.get("vat_amount"))
    base_total = sum((t[0] for t in totals.values()), Decimal(0))
    vat_total = sum((t[1] for t in totals.values()), Decimal(0))
    sel = seller(invoice.get("organization"))
    buy = buyer(invoice, reason)
    body = {
        "R03G10S": EXEMPT_MARK if all(c == RATE_EXEMPT for c in codes) else None,
        "HORIG1": 1 if reason else None, "HTYPR": reason,
        "HFILL": tax_xml._as_date(invoice.get("invoice_date")),
        "HNUM": number_of(invoice.get("invoice_number"), _("податкової накладної")),
        **_party_values(sel, buy),
        "R04G11": money(base_total + vat_total), "R03G11": money(vat_total),
        **_total_values(totals, INVOICE_TOTALS),
    }
    return body, columns, sel


def invoice_document(name, fill_date=None):
    """(file_name, bytes) of the J1201016 / F1201016 of a posted Tax Invoice."""
    invoice = frappe.get_doc("Tax Invoice", name)
    if invoice.docstatus != 1:
        _fail(_("Сформувати XML можна лише для проведеного документа"))
    body, columns, sel = invoice_body(invoice)
    body["HBOS"], body["HKBOS"] = signer(invoice.organization, invoice.invoice_date)
    return _export(sel, INVOICE_SUB, invoice.organization, body, columns, invoice.invoice_date, fill_date)


def _export(sel, c_doc_sub, organization, body, columns, document_date, fill_date):
    fill_date = tax_xml._as_date(fill_date or today())
    # the date of the site (Київ), not of the server clock
    if fill_date > tax_xml._as_date(today()):
        _fail(_("Дата заповнення не може бути в майбутньому"))
    profile = REGISTRY.resolve(sel.c_doc, c_doc_sub, VERSION, document_date)
    head = head_values(profile, sel.tin, tax_office(organization), body["HNUM"], document_date, fill_date)
    data = build(profile, head, body, columns)
    return tax_xml.file_name(profile, head_params(head)), data


# ---------------------------------------------------------------------- the adjustment calculation


def adjustment_rows(adjustment, invoice_rows):
    """The columns of section Б and the totals of an adjustment.

    One row of BeeOne changes either the quantity (columns 7, 8: G5 the change, G6 the price) or the price (columns
    9, 10: G7 the change, G8 the quantity), as the form wants; a row that clears the invoice row is a return (103).
    """
    columns = {c: [] for c in ("G001", "G21", "G22", "G3S", "G4", "G33", "G4S", "G105_2S", "G5", "G6", "G7", "G8",
                               "G008", "G009", "G010", "G11_10")}
    totals = {}
    by_idx = {int(r.get("idx") or 0): r for r in invoice_rows}
    for number, row in enumerate(adjustment.get("items") or [], 1):
        source = by_idx.get(int(row.get("invoice_row") or 0)) or {}
        if not row.get("invoice_row"):
            _fail(_("У рядку {0} не вказано рядок податкової накладної").format(row.get("idx")))
        code = rate_code(row.get("vat_rate") or source.get("vat_rate"))
        qty_before, qty_after = Decimal(str(row.get("qty_before") or 0)), Decimal(str(row.get("qty_after") or 0))
        price_before, price_after = money(row.get("price_before")), money(row.get("price_after"))
        qty_change, price_change = qty_after - qty_before, price_after - price_before
        if qty_change and price_change:
            _fail(_("У рядку {0} змінено і кількість, і ціну: для ЄРПН розділіть зміну на два рядки").format(
                row.get("idx")))
        if not qty_change and not price_change:
            _fail(_("У рядку {0} не змінено ні кількість, ні ціну").format(row.get("idx")))
        reason = ADJUST_PRICE if price_change else (ADJUST_RETURN if not qty_after else ADJUST_QTY)
        uktzed, dkpp = _goods_codes(row.get("uktzed_code") or source.get("uktzed_code"))
        unit, unit_code = _uom(source.get("uom"))
        for column, value in (
            ("G001", int(row.get("invoice_row"))), ("G21", reason), ("G22", number),
            ("G3S", _description(row if row.get("item_description") else source)),
            ("G4", uktzed), ("G33", dkpp), ("G4S", unit), ("G105_2S", unit_code),
            ("G5", plain(qty_change) if qty_change else None), ("G6", plain(price_before) if qty_change else None),
            ("G7", plain(price_change) if price_change else None), ("G8", plain(qty_before) if price_change else None),
            ("G008", code),
            ("G009", _benefit(source.get("exemption_code"), row.get("idx")) if code == RATE_EXEMPT else None),
            ("G010", money(row.get("delta_base"))), ("G11_10", money(row.get("delta_vat"))),
        ):
            columns[column].append(value)
        _add_totals(totals, code, row.get("delta_base"), row.get("delta_vat"))
    if not totals:
        _fail(_("Розрахунок коригування не змінює суми"))
    return columns, totals


def adjustment_body(adjustment, invoice):
    """(body values, table columns, seller) of an adjustment calculation to `invoice`."""
    reason = reason_code_of(invoice)
    columns, totals = adjustment_rows(adjustment, invoice.get("items") or [])
    vat_total = sum((t[1] for t in totals.values()), Decimal(0))
    sel = seller(adjustment.get("organization") or invoice.get("organization"))
    buy = buyer(invoice, reason)
    invoice_codes = [rate_code(r.get("vat_rate")) for r in invoice.get("items") or []]
    # ПКУ п. 192.1: a decrease of the compensation to the seller is registered by the buyer, the rest by the seller
    by_buyer = vat_total < 0 and not reason
    body = {
        "HERPN": 1 if by_buyer else None, "HERPN0": None if by_buyer else 1,
        "R03G10S": EXEMPT_MARK if invoice_codes and all(c == RATE_EXEMPT for c in invoice_codes) else None,
        "HORIG1": 1 if reason else None, "HTYPR": reason,
        "HFILL": tax_xml._as_date(adjustment.get("adjustment_date")),
        "HNUM": number_of(adjustment.get("adjustment_number"), _("розрахунку коригування")),
        "HPODFILL": tax_xml._as_date(invoice.get("invoice_date")),
        "HPODNUM": number_of(invoice.get("invoice_number"), _("податкової накладної")),
        **_party_values(sel, buy),
        "R001G03": money(vat_total),
        **_total_values(totals, ADJUSTMENT_TOTALS),
    }
    return body, columns, sel


def adjustment_document(name, fill_date=None):
    """(file_name, bytes) of the J1201216 / F1201216 of a posted Tax Invoice Adjustment."""
    adjustment = frappe.get_doc("Tax Invoice Adjustment", name)
    if adjustment.docstatus != 1:
        _fail(_("Сформувати XML можна лише для проведеного документа"))
    if not adjustment.get("tax_invoice"):
        _fail(_("Не вказано податкову накладну, до якої складено розрахунок коригування"))
    invoice = frappe.get_doc("Tax Invoice", adjustment.tax_invoice)
    body, columns, sel = adjustment_body(adjustment, invoice)
    body["HBOS"], body["HKBOS"] = signer(adjustment.organization, adjustment.adjustment_date)
    return _export(sel, ADJUSTMENT_SUB, adjustment.organization, body, columns, adjustment.adjustment_date,
                   fill_date)
