# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The XML of the corporate income tax declaration: J01001xx with the appendices АВ J01116xx and РІ J01118xx (наказ МФУ
№ 897 у ред. № 101 зі змінами; СКЗ spr_ver.xml: v26 for the periods ending 01.04.2024–31.03.2025, v27 — the half-year
2025, v28 — the three quarters 2025, v29 from 01.10.2025, no end date), so that a correcting declaration of 2025 can be
filed too. The elements BeeOne writes are the same in the four versions (v29 only adds lines BeeOne does not fill).

The values are those of the blank (blanks/forms/profit_return.py): the declaration lines 01–04, 06, 16–22 and the totals
of РІ (01, 02, 03, 3.2.4) and the lines of АВ (1, 1.1–1.5, 2–6) — the money of the blank is read back into numbers,
nothing is computed again. An appendix goes with the declaration only when it has data (as the blank prints it): РІ —
the differences, АВ — the dividends paid in the period (ПКУ ст. 57.1¹, line 20 АВ). BeeOne keeps no data of the other
appendices (ПЗ, ЗП, ПН, АМ, ТЦ, ЦП, ВП, ПП, КІК, ДІЯ, МПЗ, ОВ …): a report with a reduction of the tax (line 16 ЗП) is not
exported, the appendix ЗП is required for it (docs/звітність/декларація-прибуток.md › Додатки).

The period of the declaration is cumulative from the beginning of the year: the 2nd quarter is «півріччя» (PERIOD_TYPE 3),
the 3rd — «три квартали» (4), the 4th — «рік» (5); a payer with the base period «year» files only the annual one (H02).

The helpers of the head of the body (name, codes, address, tax office, signers) are shared by the declarations of this
group (ep_llc, ep_fop, property_income_return, excise_return).
"""

import re

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from beeone_app.tax_reporting.xml_export import Document, XmlExportError

# (the first last day of a period the version is for, the declaration, the appendix РІ, the appendix АВ) — spr_ver.xml
# of СКЗ (D_BEGIN of the version; each one ends where the next begins)
VERSIONS = [
    (valid_from, ("J01", "001", ver), ("J01", "118", ver), ("J01", "116", ver))
    for valid_from, ver in (("2024-04-01", "26"), ("2025-04-01", "27"), ("2025-07-01", "28"), ("2025-10-01", "29"))
]

CUMULATIVE = {1: "quarter", 2: "half_year", 3: "nine_months", 4: "year"}
PERIOD_MARKS = {"quarter": "H1KV", "half_year": "HHY", "nine_months": "H3KV", "year": "HY"}
TYPE_MARKS = {"original": "HZ", "new_original": "HZN", "correcting": "HZU"}


# ---------------------------------------------------------------- shared by the declarations of this group


def number(text):
    """A number of the money the blank prints («1 234,56», «(130 000,00)» negative, "" — none)."""
    if text in (None, ""):
        return None
    if isinstance(text, (int, float)):
        return text
    text = str(text).replace("\xa0", "").replace(" ", "").replace(",", ".")
    negative = text.startswith("(") and text.endswith(")")
    value = flt(text.strip("()"))
    return -value if negative else value


def numbers(values, names=None):
    """{element: number} of the blank values (only the given elements; empty ones left out)."""
    out = {}
    for name, text in values.items():
        if names is not None and name not in names:
            continue
        value = number(text)
        if value is not None:
            out[name] = value
    return out


def version(doc, versions, what):
    """The forms valid for the last day of the period of the report (the latest version not after it)."""
    end = getdate(doc.period_to)
    found = None
    for valid_from, *forms in versions:
        if end >= getdate(valid_from):
            found = forms
    if found is None:
        raise XmlExportError(_("Форма {0} за період до {1} не формується в BeeOne (немає схеми ДПС цієї версії)")
                             .format(what, frappe.utils.formatdate(versions[0][0])))
    return found


def cumulative_periodicity(doc):
    """The periodicity of a declaration filed with a cumulative total: the quarter N is the N-th cumulative period."""
    if (doc.get("periodicity") or "quarter") == "quarter":
        return CUMULATIVE.get(int(doc.get("period_number") or 1), "year")
    return doc.periodicity


def use_cumulative_period(doc):
    """PERIOD_TYPE of the head and of the file name of a cumulative declaration (xml_export.period_of reads the
    periodicity of the report): the in-memory report is switched to the cumulative period; it is not saved."""
    doc.periodicity = cumulative_periodicity(doc)


def type_mark(doc):
    return TYPE_MARKS.get(doc.get("report_type") or "original", "HZ")


def correction_marks(doc, period_mark, year_element="HZYP", suffix="P"):
    """The corrected period of a correcting declaration (the period of the report itself)."""
    if (doc.get("report_type") or "original") != "correcting":
        return {}
    return {f"{period_mark}{suffix}": 1, year_element: getdate(doc.period_to).year}


def corrected_report(doc):
    """The declaration a correcting one corrects: the latest earlier report of the kind, the organization and the
    period (the filed ones first), not the report itself, not rejected, outdated or cancelled."""
    base = {"organization": doc.organization, "report_kind": doc.report_kind, "period_to": getdate(doc.period_to),
            "docstatus": ["!=", 2]}
    if doc.get("name"):
        base["name"] = ["!=", doc.name]
    if doc.get("creation"):
        base["creation"] = ["<", doc.creation]
    for status in (["in", ["sent", "accepted"]], ["not in", ["rejected", "outdated"]]):
        names = frappe.get_all("Regulated Report", filters={**base, "status": status}, pluck="name",
                               order_by="creation desc", limit_page_length=1)
        if names:
            return frappe.get_doc("Regulated Report", names[0])
    raise XmlExportError(_("Не знайдено декларацію за період, що уточнюється: рядки виправлення помилок не формуються"))


def is_correcting(doc):
    return (doc.get("report_type") or "original") == "correcting"


def organization(doc):
    return frappe.db.get_value(
        "Organization", doc.organization,
        ["full_name", "title", "edrpou", "rnokpp", "legal_address", "phone", "email", "main_kved", "proprietor_name"],
        as_dict=True) or frappe._dict()


def tax_office_name(doc):
    name = frappe.db.get_value("Reporting Setting", {"organization": doc.organization, "disabled": 0},
                               "tax_office_name")
    if not (name or "").strip():
        raise XmlExportError(_("У налаштуванні подання не вказано найменування контролюючого органу"))
    return name.strip()


def kved(org, required=True):
    """(code, title) of the main KVED of the organization (DGkved: 46.90, 01.1)."""
    code, title = None, None
    if org.main_kved:
        code, title = frappe.db.get_value("Economic Activity", org.main_kved, ["code", "title"]) or (org.main_kved, None)
    code = (code or "").strip()
    if not re.fullmatch(r"\d{2}\.(\d{1,2}|\d{2}\.\d)", code):
        if required:
            raise XmlExportError(_("В організації не вказано основний КВЕД (формат 46.90)"))
        return None, None
    return code, (title or code).strip()


def contacts(org):
    """HZIP / HTEL / HEMAIL as the XSD takes them (an element of a wrong pattern is left out)."""
    out = {}
    found = re.search(r"\b(\d{5})\b", org.legal_address or "")
    if found:
        out["HZIP"] = found.group(1)
    phone = re.sub(r"[^0-9 ()\-+.,;]", "", org.phone or "").strip()
    if len(re.sub(r"\D", "", phone)) >= 4:
        out["HTEL"] = phone
    if re.fullmatch(r"[^@\s]+@[^@\s]+", (org.email or "").strip()):
        out["HEMAIL"] = org.email.strip()
    return out


def signers(doc, head_required=True, chief_accountant=True):
    """HBOS / HKBOS (the head, required) and HBUH / HKBUH (the chief accountant) of the blank header."""
    from beeone_app.tax_reporting.blanks.values import header

    head = header(doc)
    out = {}
    name, tin = (head.get("HBOS") or "").strip(), re.sub(r"\s", "", head.get("HKBOS") or "")
    if head_required and not (name and re.fullmatch(r"\d{9,10}|[А-ЯІЇЄҐ]{2}\d{6}", tin)):
        raise XmlExportError(_("Не вказано керівника організації або його РНОКПП (відповідальні особи)"))
    out.update({"HBOS": name or None, "HKBOS": tin or None})
    if chief_accountant:
        buh, buh_tin = (head.get("HBUH") or "").strip(), re.sub(r"\s", "", head.get("HKBUH") or "")
        if buh and re.fullmatch(r"\d{9,10}|[А-ЯІЇЄҐ]{2}\d{6}", buh_tin):
            out.update({"HBUH": buh, "HKBUH": buh_tin})
    return out


def fill_date(doc):
    """HFILL: the D_FILL of the head (xml_export puts it into doc.flags), else the filing date, else today."""
    flags = getattr(doc, "flags", None) or doc.get("flags") or {}
    return getdate(flags.get("xml_fill_date") or doc.get("filed_on") or nowdate())


def legal_head(doc, org=None, with_kved=True):
    """The head of the body of a legal entity: HNAME, HTIN, HKVED, HLOC, contacts, HSTI."""
    org = org or organization(doc)
    code = re.sub(r"\D", "", org.edrpou or org.rnokpp or "")
    if not code:
        raise XmlExportError(_("В організації не вказано код ЄДРПОУ"))
    if not (org.legal_address or "").strip():
        raise XmlExportError(_("В організації не вказано юридичну адресу"))
    values = {"HNAME": org.full_name or org.title or doc.organization, "HTIN": code,
              "HLOC": org.legal_address.strip(), **contacts(org), "HSTI": tax_office_name(doc)}
    if with_kved:
        values["HKVED"] = kved(org)[0]
    return values


# ---------------------------------------------------------------- the declaration


def documents(doc):
    from beeone_app.tax_reporting.blanks.forms import profit_return as blank

    main_form, ri_form, av_form = version(doc, VERSIONS, "J0100129")
    form = blank.form_values(doc)
    ri, av = blank.ri_values(doc), blank.av_values(doc)
    if number(form.get("R016G3")):
        raise XmlExportError(_("Рядок 16 ЗП (зменшення податку) потребує додатка ЗП, його BeeOne не формує"))
    annual_base = (doc.get("periodicity") or "quarter") == "year"
    periodicity = cumulative_periodicity(doc)
    mark = PERIOD_MARKS[periodicity]
    year = getdate(doc.period_to).year
    common = {type_mark(doc): 1, "HZY": year, mark: 1}

    body = {**common, "H02" if annual_base else "H01": 1, **correction_marks(doc, mark), **legal_head(doc)}
    body.update(numbers(form, ("R001G3", "R002G3", "R003G3", "R004G3", "R006G3", "R017G3", "R018G3", "R019G3",
                               "R020G3", "R021G3", "R022G3")))
    if body.get("R006G3"):
        body["R006G1"] = number(form.get("R006G1"))
    if av:
        body["HD1"] = 1  # «Наявність додатків: АВ»
    if ri:
        body["HD6"] = 1  # «Наявність додатків: РІ»
    sign = signers(doc)
    body.update({**sign, "HFILL": fill_date(doc)})
    out = [Document(*main_form, body, title=_("Декларація з податку на прибуток"))]
    for values, form_, title in ((av, av_form, _("Додаток АВ до декларації з податку на прибуток")),
                                 (ri, ri_form, _("Додаток РІ до декларації з податку на прибуток"))):
        if not values:
            continue
        appendix = {**common, "HTIN": body["HTIN"], **numbers(values), "HBOS": sign["HBOS"]}
        if sign.get("HBUH"):
            appendix["HBUH"] = sign["HBUH"]
        out.append(Document(*form_, appendix, title=title))
    use_cumulative_period(doc)
    return out
