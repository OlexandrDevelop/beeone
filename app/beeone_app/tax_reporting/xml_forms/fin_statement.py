# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The XML of «Фінансова звітність» (Ф1 + Ф2) for ДПС by the form of the accounting policy on the report date:

- full (НП(С)БО 1): J0900108 «Баланс (Звіт про фінансовий стан)» (наказ Мінфіну № 627 від 27.06.2013, in force from
  the 2nd half of 2013, no later version in СКЗ 1.34.0.0) with J0900207 «Звіт про фінансові результати» (наказ № 73
  від 07.02.2013) as its linked document; whole thousands;
- small (НП(С)БО 25, Ф1-м + Ф2-м): J0901107 (наказ № 226 від 31.05.2019, from 01.07.2019), one document, thousands
  with one decimal;
- micro (Ф1-мс + Ф2-мс): J0901205 (наказ № 588 від 29.09.2020, from 01.10.2020), one document.

The amounts are those of the printed form (blanks/forms/fin_statement: the ledger by the formulas of the balance and
of Ф2, a line changed by hand wins); a line of the form is `R<line>G3` (the start of the year / the period) and
`R<line>G4` (the end of the period / the previous year). The lines «у дужках» are positive as on the form; the tax of
Ф2 (R2300) is negative as 1С writes it into J0900207. The head of the body is as 1С fills it: HFILL — the day after the
period (the «Дата (рік, місяць, число)» of the codes), HPERIOD — the date of the balance «31 грудня», HZY — the year.

The helpers here (header, Version, lines) are shared by the other financial statements (Ф3, Ф4, Ф5).
"""

import re
from datetime import timedelta
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.blanks.forms import fin_common as fc
from beeone_app.tax_reporting.blanks.forms import fin_statement as blank

MONTHS_GENITIVE = fc.MONTHS_GENITIVE
# HPERIOD1 of the small forms: the period of Ф2 by the last month («рік» for the year)
PERIOD_NAMES = {3: "I квартал", 6: "I півріччя", 9: "9 місяців", 12: "рік"}
# the KOATUU of the cities of the regional status by their name in the address (an organization registered after
# 2021 has no KOATUU of its own; J09 still requires one): used only when the organization has no code
CITY_KOATUU = (("київ", "8000000000"), ("севастопол", "8500000000"))
# the forms of the statement form: (C_DOC_SUB, C_DOC_VER) of Ф1 (or Ф1+Ф2 in one) and of Ф2
FORMS = {"full": (("001", "08"), ("002", "07")), "small": (("011", "07"),), "micro": (("012", "05"),)}
# the lines of the full balance the small form has not: folded into the line of its section that takes them (НП(С)БО
# 25: «інша поточна дебіторська заборгованість» 1155, «інші оборотні активи» 1190, «інші поточні зобов'язання» 1690 …),
# so every total of the form is the sum of its lines; (line, sign) — the withdrawn capital is subtracted as the unpaid
_OTHER_NONCURRENT = {c: "1090" for c in ("1015", "1035", "1040", "1045", "1050", "1060", "1065")}
# Ф1-м: the long-term receivables 1035 go with the long-term financial investments 1030, the line of the form (T-2814)
_SMALL_NONCURRENT = {**_OTHER_NONCURRENT, "1035": "1030"}
_OTHER_LIABILITIES = {c: "1690" for c in ("1605", "1635", "1640", "1645", "1650", "1660", "1670")}
FOLDS = {
    "small": {**_SMALL_NONCURRENT, "1115": "1190", "1180": "1190", **{c: "1155" for c in ("1120", "1130", "1140", "1145")},
              "1405": "1410", "1430": "1425", "1435": "1415", **_OTHER_LIABILITIES},
    "micro": {**_OTHER_NONCURRENT, **{c: "1090" for c in ("1000", "1005", "1020", "1030")}, "1110": "1100",
              **{c: "1190" for c in ("1115", "1160", "1170", "1180", "1200")},
              **{c: "1155" for c in ("1120", "1125", "1130", "1135", "1140", "1145")},
              **{c: "1400" for c in ("1405", "1410", "1415", "1435")}, "1430": "1425",
              **_OTHER_LIABILITIES, **{c: "1690" for c in ("1610", "1665", "1700")}},
}
# a fold across the totals (micro: 1200 into 1195, 1700 into 1695)
FOLDED_TOTALS = {"1200": "1195", "1700": "1695"}


class Version(str):
    """C_DOC_VER of a form: «08» in the name of the XSD and of the file, «8» in the XML (the XSD of ДПС fix it as
    `fixed="8"` and the type DGC_DOC_VER of LINKED_DOCS forbids the leading zero)."""

    def __str__(self):
        return str(int(self))

    def __format__(self, spec):
        # f"{c_doc}{c_doc_sub}{c_doc_ver}.xsd" and the file name keep the two digits
        return format(str.__str__(self), spec)


def document(c_doc, c_doc_sub, c_doc_ver, body, title=None):
    return xml_export.Document(c_doc, c_doc_sub, Version(c_doc_ver), body, title=title)


def body_names(xsd):
    return {e.name for e in xml_export.schema(xsd).body}


def koatuu(organization):
    """The КОАТУУ of the organization (HKOATUU, required by J09: 10 digits)."""
    code = ""
    if frappe.db.has_column("Organization", "koatuu"):
        code = re.sub(r"\D", "", frappe.db.get_value("Organization", organization, "koatuu") or "")
    if not code:
        address = (frappe.db.get_value("Organization", organization, "legal_address") or "").lower()
        code = next((value for city, value in CITY_KOATUU if city in address), "")
    if not re.fullmatch(r"\d{9,10}", code):
        raise xml_export.XmlExportError(
            _("Для XML фінансової звітності потрібен код КОАТУУ організації (10 цифр): схема ДПС його вимагає"))
    return code


def _phone(text):
    phone = re.sub(r"[^0-9 ()\-+.,;]", "", text or "").strip()
    return phone if len(phone) >= 4 else None


def balance_date(doc):
    """«31 грудня» — HPERIOD (the date of the balance without the year, as 1С writes it)."""
    end = getdate(doc.period_to)
    return f"{end.day} {MONTHS_GENITIVE[end.month - 1]}"


def period_name(doc):
    month = getdate(doc.period_to).month
    return PERIOD_NAMES.get(month) or f"{month} місяців"


def header(doc, xsd, headcount=False):
    """The head of the body of a financial statement: only the elements the XSD of the form has."""
    from beeone_app.tax_reporting.blanks import values as blank_values

    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou", "legal_address",
                                                                  "phone", "main_kved"], as_dict=True) or {}
    names = body_names(xsd)
    people = blank_values.header(doc)
    end = getdate(doc.period_to)
    form_title, form_code = fc._legal_form(org.full_name or org.title or "")
    kved_title, kved_code = fc._activity(org.main_kved)
    values = {
        "HFILL": end + timedelta(days=1), "HNAME": org.full_name or org.title or doc.organization,
        "HTIN": xml_export.organization_code(doc.organization),
        "HKOPFG_S": form_title or None, "HKOPFG": form_code or None,
        "HKVED_S": kved_title or None, "HKVED": kved_code if re.fullmatch(r"\d{2}\.\d{1,2}(\.\d)?", kved_code or "") else None,
        "HLOC": org.legal_address or None, "HTEL": _phone(org.phone),
        "HPERIOD": balance_date(doc), "HZY": end.year, "HBOS": people.get("HBOS") or None, "HBUH": people.get("HBUH") or None,
    }
    if "HKOATUU" in names:
        values["HKOATUU"] = koatuu(doc.organization)
    if headcount and "HKIL" in names:
        values["HKIL"] = int(fc.average_headcount(doc) or 0) or None
    if not values["HBOS"]:
        raise xml_export.XmlExportError(_("Не вказано керівника організації (відповідальні особи): він підписує звітність"))
    return {k: v for k, v in values.items() if k in names}


def lines(xsd, data, columns=(3, 4), negate=()):
    """{R<line>G<column>: value} of the lines {code: (value of the 1st column, of the 2nd, …)} the XSD has; zero left out."""
    names = body_names(xsd)
    out = {}
    for code, values in data.items():
        for column, value in zip(columns, values):
            name = f"R{code}G{column}"
            value = fc.dec(value)
            if name in names and value:
                out[name] = -value if code in negate else value
    return out


def fold(balance, form):
    """{code: [opening, closing]} of the balance with the lines the small (micro) form has not added to the line that
    takes them (FOLDS); a fold out of a total (1200, 1700 of the micro form) is added to the total it moves to."""
    out = {code: [fc.dec(v[0]), fc.dec(v[1])] for code, v in balance.items()}
    for code, target in FOLDS.get(form, {}).items():
        values = out.pop(code, None)
        if not values:
            continue
        for column in (0, 1):
            out.setdefault(target, [Decimal(0), Decimal(0)])[column] += values[column]
            if code in FOLDED_TOTALS and form == "micro":
                out.setdefault(FOLDED_TOTALS[code], [Decimal(0), Decimal(0)])[column] += values[column]
    return out


def documents(doc):
    form = blank.statement_form(doc)
    if form == "full":
        (sub1, ver1), (sub2, ver2) = FORMS["full"]
        f1, f2 = f"J09{sub1}{ver1}.xsd", f"J09{sub2}{ver2}.xsd"
        balance = blank.balance(doc, 0)
        results = blank.results_full(doc)
        body1 = {**header(doc, f1, headcount=True), "H01": 1, **lines(f1, {c: v[:2] for c, v in balance.items()})}
        body2 = {**header(doc, f2), **lines(f2, {c: v[:2] for c, v in results.items()}, negate={"2300"})}
        return [document("J09", sub1, ver1, body1, "Ф1 «Баланс»"),
                document("J09", sub2, ver2, body2, "Ф2 «Звіт про фінансові результати»")]
    micro = form == "micro"
    ((sub, ver),) = FORMS["micro" if micro else "small"]
    xsd = f"J09{sub}{ver}.xsd"
    balance = fold(blank.balance(doc, 1), form)
    results = blank.results_small(doc, micro, 1)
    body = {
        **header(doc, xsd, headcount=True),
        **lines(xsd, {c: v[:2] for c, v in balance.items() if not c.startswith("2")}),
        "HPERIOD1": period_name(doc), "HZY1": getdate(doc.period_to).year,
        **lines(xsd, {c: v[:2] for c, v in results.items()}),
    }
    title = "Ф1-мс, Ф2-мс (мікропідприємство)" if micro else "Ф1-м, Ф2-м (мале підприємство)"
    return [document("J09", sub, ver, body, title)]


def totals(doc):
    """(assets 1300, equity and liabilities 1900, net result 2350) at the end of the period, in the unit of the form —
    the check of a built package."""
    form = blank.statement_form(doc)
    balance = blank.balance(doc, 0 if form == "full" else 1)
    results = blank.results_full(doc) if form == "full" else blank.results_small(doc, form == "micro", 1)
    result = fc.dec(results.get("2350", [0])[0]) - fc.dec(results.get("2355", [0])[0])
    return fc.dec(balance["1300"][1]), fc.dec(balance["1900"][1]), Decimal(result)
