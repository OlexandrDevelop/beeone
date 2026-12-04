"""XSD-backed XML for the 2026 State Statistics forms (T-2574)."""
import re

from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.blanks.forms import _staff_common as s
from beeone_app.tax_reporting.xml_forms import fin_statement as fs
from beeone_app.tax_reporting.xml_forms import profit_return as common

FORMS = {
    "stat_wage_debt": ("S02", "201", "04", "Звіт про заборгованість із оплати праці"),
    "stat_investments": ("S10", "002", "19", "Капітальні інвестиції"),
    "stat_wholesale": ("S06", "013", "18", "Оптовий товарооборот"),
    "stat_retail_stock": ("S06", "003", "21", "Роздрібна торгівля"),
    "stat_services_trade": ("S05", "009", "13", "Послуги зовнішньоекономічної діяльності"),
    "stat_ict": ("S13", "001", "13", "Інформаційно-комунікаційні технології"),
}


def _body_names(xsd):
    return fs.body_names(xsd)


def _org(doc):
    info = s.org_info(doc.organization)
    code = fs.koatuu(doc.organization)
    head, _tin = s.person(doc.organization, "head")
    return info, code, head


def respondent(doc, names):
    """The block «Респондент» of a Держстат form: ЄДРПОУ, name, OBL / RAY (КОАТУУ), phone, e-mail, the head — only
    the elements the XSD has."""
    info, code, head = _org(doc)
    out = {}
    for name, value in (("FIRM_EDRPOU", info.code), ("FIRM_NAME", info.name), ("OBL", code[:2]),
                        ("RAY", code[2:5]), ("VIK_TEL", info.phone), ("VIK_EMAIL", info.email), ("RUK", head)):
        if name in names and value:
            out[name] = value
    return out


def _rows(doc):
    return {str(r.row_code): r.value if r.value not in (None, "") else r.text_value for r in doc.get("rows") or []}


def _mapping(kind, values):
    maps = {
        "stat_wage_debt": (("debt", "A2010_1"), ("employees", "A2020_1"), ("accrual", "A2030_1")),
        "stat_investments": (("total", "A2000_1"), ("buildings", "A2100_1"), ("machines", "A2110_1"), ("intangibles", "A2140_1")),
        "stat_wholesale": (("turnover", "A201_1"), ("stock", "A201_2")),
        "stat_retail_stock": (("sales", "A201_1"), ("stock", "A299_2")),
        "stat_ict": tuple((key, name) for key, name in zip(values, ("A11", "A12_1", "A12_2", "A13_1", "A13_2", "A13_3", "A13_4", "A13_5"))),
    }
    if kind == "stat_services_trade":
        return tuple((key, "T1RXXXXG9") for key in values)
    return maps[kind]


def body(kind, doc):
    c_doc, sub, version, _title = FORMS[kind]
    xsd = f"{c_doc}{sub}{version}.xsd"
    names = _body_names(xsd)
    info, code, head = _org(doc)
    out = {}
    values = _rows(doc)
    table_values = {}
    for key, name in _mapping(kind, values):
        if name not in names or values.get(key) in (None, "", 0, "0"):
            continue
        if name.startswith("T"):
            table_values[name] = {len(table_values.get(name, {})) + 1: values[key]}
        else:
            out[name] = values[key]
    for name, row_values in table_values.items():
        out[name] = row_values
    for name, value in (("FIRM_EDRPOU", info.code), ("FIRM_NAME", info.name), ("OBL", code[:2]),
                        ("RAY", code[2:5]), ("VIK_TEL", info.phone), ("VIK_EMAIL", info.email), ("RUK", head)):
        if name in names and value:
            out[name] = value
    if not any(k.startswith("A") or k.startswith("T") for k in out):
        if "ZERO_ZVIT" in names:
            out["ZERO_ZVIT"] = 1
    return out


def documents(doc):
    kind = doc.report_kind
    if kind not in FORMS:
        raise xml_export.XmlExportError(_("Невідома статистична форма: {0}").format(kind))
    c_doc, sub, version, title = FORMS[kind]
    if (doc.periodicity or "quarter") != ("month" if kind == "stat_wage_debt" else "year" if kind == "stat_ict" else "quarter"):
        raise xml_export.XmlExportError(_("Неправильна періодичність форми {0}").format(title))
    return [fs.document(c_doc, sub, version, body(kind, doc), title)]
