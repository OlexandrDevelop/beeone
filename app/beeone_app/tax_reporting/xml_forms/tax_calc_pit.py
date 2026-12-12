# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The XML of the Податковий розрахунок сум доходу … ПДФО, військового збору та ЄСВ — one package per MONTH:

- the main form J0500110 / J0500111 (title page with the numbers of the staff, розділ I «нарахування доходу та ЄСВ»);
- Д1 J0510110 / J0510111 «Відомості про нарахування заробітної плати застрахованим особам» (ЄСВ by person and month);
- Д4 (4ДФ) J0510410 / J0510411 «Відомості про суми нарахованого доходу, утриманого та сплаченого ПДФО та ВЗ»;
- Д5 J0510510 «Відомості про трудові відносини» when somebody is hired, transferred or dismissed in the month.

The versions (the register of the forms of ДПС, spr_ver.xml of СКЗ 1.34.0.0, and наказ МФУ № 243):

- v10 — наказ МФУ № 4 у редакції наказу № 39 від 24.01.2025 (зі змінами наказу № 53 від 30.01.2025): from the period
  January 2025; the form of a legal entity is MONTHLY since then (HZY / HZM, one column G3);
- v11 — у редакції наказу № 243 від 07.05.2026 (in force from 17.07.2026): from the period July 2026 (the first
  розрахунок under it is the one for July 2026, filed by 20.08.2026). The XSD of v11 come from l10n_ua (СКЗ 1.34 is
  older); Д5 / Д6 v11 are the official unmodified schemas from SKZ 1.34.9.0 (see xsd/README.md).
  Д6 is emitted only for HR records of qualifying special service.

The kinds `tax_calc_pit` (4ДФ) and `ssc_report` (Д1) of BeeOne are two parts of ONE розрахунок: Д1 is never filed
alone. Either of them gives the whole package; the part the report does not keep itself is taken from the report of the
other kind of the same period (its stored rows) or counted by the generator for the month (unified_tax_calculation).

A report of BeeOne is quarterly (the generator counts quarters): `documents(doc)` builds a monthly report, a quarterly
one gives its months with `month_files(doc)` (three packages; xml_export.download_xml knows only one package — see the
report of the task). The values come from the blank module (blanks/forms/tax_calc_pit.py: the stored rows of Д1 / 4ДФ,
the staff numbers, the days of the month), nothing of the tax is recomputed.
"""

import copy
import math
import re
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, add_months, flt, getdate, nowdate

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.blanks.forms import _staff_common as staff
from beeone_app.tax_reporting.blanks.forms import tax_calc_pit as blank
from beeone_app.tax_reporting.xml_export import Document, XmlExportError
from beeone_app.tax_reporting.xml_forms import amount

C_DOC = "J05"
MAIN, D1, D4, D5, D6 = "001", "101", "104", "105", "106"
# (first month of the period, version): the latest one not after the month is used
VERSIONS = ((date(2025, 1, 1), "10"), (date(2026, 7, 1), "11"))
TYPES = {"original": "HZ", "new_original": "HZN", "correcting": "HZU"}
CIVIL = "civil_contract"
CORRECTIONS = ("new_original", "correcting")
# Д5 column 07 «Категорія особи»: 1 — наймані працівники (з трудовою книжкою), 3 — особи за ЦПД
D5_CATEGORY = {CIVIL: 3}
GENDER = {"male": 1, "female": 0}  # Д1 column 06: Ч — 1, Ж — 0


# ---------------------------------------------------------------- the period and the version


def version_of(month) -> str:
    """The version of the forms for the month (C_DOC_VER); a period before 2025 (quarterly v9) is not made."""
    month = getdate(month)
    found = None
    for start, version in VERSIONS:
        if month >= start:
            found = version
    if not found:
        raise XmlExportError(_("XML Податкового розрахунку за періоди до 2025 року (квартальна форма) не формується"))
    return found


def months_of(doc) -> list[date]:
    """The first days of the months of the period of the report."""
    start, end = getdate(doc.period_from), getdate(doc.period_to)
    out, month = [], date(start.year, start.month, 1)
    while month <= end:
        out.append(month)
        month = getdate(add_months(month, 1))
    return out


def month_doc(doc, month):
    """A copy of the report narrowed to one month (the head of the XML takes its period from it)."""
    month = getdate(month)
    copy_ = copy.copy(doc)
    for key, value in (("periodicity", "month"), ("period_from", month), ("period_to", _bounds(month)[1]),
                       ("period_number", month.month), ("year", month.year)):
        setattr(copy_, key, value)
    copy_.from_quarter = (doc.get("periodicity") or "month") != "month"  # the stored 4ДФ of a quarter is not split
    return copy_


def month_packages(doc, fill_date=None) -> list[list[tuple[str, bytes]]]:
    """A package per period: one quarterly package for FOP from the III quarter 2026 (F05 v11), else one package per
    month with data (F05 v10 of FOP up to the II quarter 2026 is monthly, as the form of a legal entity)."""
    if _quarterly(doc):
        return [xml_export.report_files(doc, fill_date)]
    packages = []
    for month in months_of(doc):
        one = month_doc(doc, month)
        if _has_data(one, month):
            packages.append(xml_export.report_files(one, fill_date))
    if not packages:
        raise XmlExportError(_("Звіт не має даних для XML"))
    return packages


def month_files(doc, fill_date=None) -> list[tuple[str, bytes]]:
    """The files of all the months of the report that have data."""
    return [item for package in month_packages(doc, fill_date) for item in package]


def _quarterly(doc) -> bool:
    """True for the quarterly Розрахунок of FOP (F05 v11, from the period July 2026); for the periods before it FOP files
    the monthly F05 v10."""
    if not _is_fop(doc.organization) or (doc.get("periodicity") or "quarter") != "quarter":
        return False
    return version_of(months_of(doc)[0]) == "11"


def _month(doc) -> date:
    if (doc.get("periodicity") or "month") != "month":
        raise XmlExportError(_("Податковий розрахунок подається щомісяця: XML квартального звіту формується окремим пакетом за кожен місяць кварталу"))
    end = getdate(doc.period_to)
    return date(end.year, end.month, 1)


# ---------------------------------------------------------------- the rows of the month


def _key(month):
    return getdate(month).strftime("%Y-%m")


def _bounds(month):
    month = getdate(month)
    return month, getdate(add_days(add_months(month, 1), -1))


def _stored(doc, kind, code):
    """The stored rows of the appendix of `kind`: of the report itself, else of the latest report of that kind of the
    organization whose period covers the month (None when there is none)."""
    if doc.get("report_kind") == kind:
        return blank._appendix(doc, code) or None
    other = frappe.get_all("Regulated Report", filters={
        "organization": doc.organization, "report_kind": kind, "docstatus": ["<", 2],
        "period_from": ["<=", getdate(doc.period_from)], "period_to": [">=", getdate(doc.period_to)]},
        pluck="name", order_by="modified desc", limit=1)
    return (blank._appendix(frappe.get_doc("Regulated Report", other[0]), code) or None) if other else None


def _d1_key(row):
    return (row.get("tin"), str(row.get("ssc_category") or ""), row.get("accrual_month") or "",
            str(row.get("accrual_type") or ""))


def _pit_key(row):
    return (row.get("tin"), str(row.get("income_code") or ""))


def removed_rows(doc, code, rows, key, month=None) -> list[dict]:
    """The rows of the filed original that a correction no longer has: they go again with the flag 1 («вилучено»), the
    wrong row of a «звітний новий» / «уточнюючий» Розрахунок is taken away this way. A row the user marked by
    `row_flag` = 1 himself is kept as it is."""
    if doc.get("report_type") not in CORRECTIONS or not doc.get("original_report"):
        return []
    original = frappe.get_doc("Regulated Report", doc.original_report)
    if original.report_kind != doc.get("report_kind") or original.name == doc.get("name"):
        return []
    kept = {key(r) for r in rows}
    return [{**r, "row_flag": 1} for r in blank._appendix(original, code)
            if r.get("row_flag") != 1 and key(r) not in kept and (month is None or r.get("earning_type") == _key(month))]


def ssc_rows(doc, month) -> list[dict]:
    """The rows of Д1 of the month: the stored rows of the `ssc_report` (by «earning_type» = the month), else the ones
    the generator counts for the month. A correction gives the rows it removes from the original too (flag 1)."""
    stored = _stored(doc, "ssc_report", "ЄСВ")
    if stored is not None:
        rows = [r for r in stored if (r.get("earning_type") or "") == _key(month)]
        if doc.get("report_kind") == "ssc_report":
            rows += removed_rows(doc, "ЄСВ", rows, _d1_key, month)
        return rows
    from beeone_app.tax_reporting.report.unified_tax_calculation import unified_tax_calculation as utc

    return utc.salary_rows(doc.organization, *_bounds(month), "ssc_report")


def pit_rows(doc, month) -> list[dict]:
    """The rows of 4ДФ of the month: the stored rows of a MONTHLY `tax_calc_pit` (a quarterly one keeps the quarter,
    it is not split), else the ones the generator counts for the month (salary 101, dividends 109)."""
    if doc.get("report_kind") == "tax_calc_pit" and (doc.get("periodicity") or "month") == "month" \
            and not doc.get("from_quarter") and getdate(doc.period_from) == getdate(month):
        rows = blank._appendix(doc, "4ДФ")
        if rows:
            return rows + removed_rows(doc, "4ДФ", rows, _pit_key)
    from beeone_app.tax_reporting.report.unified_tax_calculation import appendix_4df
    from beeone_app.tax_reporting.report.unified_tax_calculation import unified_tax_calculation as utc

    start, end = _bounds(month)
    return utc.salary_rows(doc.organization, start, end, "tax_calc_pit") + appendix_4df.dividend_rows(
        doc.organization, start, end)


def accrued_income(organization, month) -> dict:
    """{РНОКПП: (the whole income accrued for the month, employment type)} — Д1 column 16 (the accruals of the
    payroll for the month, whatever the ЄСВ base is)."""
    from beeone_app.tax_reporting.report.unified_tax_calculation import unified_tax_calculation as utc

    out, people = {}, {}
    for table, row in utc._payroll_lines(organization, *_bounds(month)):
        if table != "accruals":
            continue
        if row.employee not in people:
            emp = frappe.db.get_value("Employee", row.employee, ["individual", "employment_type"], as_dict=True) or {}
            tin = frappe.db.get_value("Individual", emp.get("individual"), "tax_id") if emp.get("individual") else None
            people[row.employee] = (tin, emp.get("employment_type"))
        tin, kind = people[row.employee]
        if tin:
            income, _kind = out.get(tin, (0.0, kind))
            out[tin] = (income + flt(row.amount), kind)
    return out


def labour_moves(organization, month) -> list[dict]:
    """The hires, transfers and dismissals of the month (Д5), in the order of the dates."""
    start, end = _bounds(month)
    rows = []
    for operation in ("hire", "transfer", "dismissal"):
        for move in staff.moves(organization, start, end, operation):
            rows.append({**move, "operation": operation})
    return sorted(rows, key=lambda r: (getdate(r["effective_date"]), r["document"]))


def _has_data(doc, month):
    return bool(ssc_rows(doc, month) or pit_rows(doc, month) or labour_moves(doc.organization, month)
                or special_service(doc.organization, month))


def special_service(organization, month):
    start, end = _bounds(month)
    return frappe.db.sql("""select s.*, e.individual from `tabEmployee Special Service` s
        join `tabEmployee` e on e.name = s.parent
        where s.parenttype = 'Employee' and s.parentfield = 'special_service'
          and e.organization = %s and s.date_from >= %s and s.date_to <= %s
        order by e.name, s.date_from, s.basis_code""", (organization, start, end), as_dict=True)


def appendix_6(doc, rows):
    """Qualifying special service entered by HR, one basis and month per record; no invented service."""
    columns = {}
    for n, row in enumerate(rows, 1):
        person = frappe.db.get_value("Individual", row.individual, ["tax_id", "full_name"], as_dict=True) or {}
        if not person.get("tax_id"):
            raise XmlExportError(_("D6: the insured person has no TIN"))
        last, first, middle, _gender = _person_names(person.tax_id, person.full_name)
        values = {"T1RXXXXG5": 1, "T1RXXXXG6S": person.tax_id, "T1RXXXXG7S": row.basis_code,
                  "T1RXXXXG81S": last, "T1RXXXXG82S": first, "T1RXXXXG83S": middle or None,
                  "T1RXXXXG9": getdate(row.date_from).day, "T1RXXXXG10": getdate(row.date_to).day,
                  "T1RXXXXG11": row.days or None, "T1RXXXXG121": row.hours or None,
                  "T1RXXXXG122": row.minutes or None, "T1RXXXXG131": row.norm_days or None,
                  "T1RXXXXG132": row.norm_hours or None, "T1RXXXXG133": row.norm_minutes or None,
                  "T1RXXXXG14S": row.order_number, "T1RXXXXG15D": row.order_date,
                  "T1RXXXXG16": int(row.season) if row.season else None,
                  "T1RXXXXG17": _row_flag(doc) if doc.get("report_type") in ("new_original", "correcting") else None}
        for key, value in values.items():
            if value not in (None, ""):
                columns.setdefault(key, {})[n] = value
    return columns


# ---------------------------------------------------------------- the requisites


def _money(value):
    """A cell of a money column of a table: the builder does not format a column type (Decimal2Column), so the text is
    given as the XSD wants it."""
    return f"{flt(value, 2):.2f}"


def _is_fop(organization_) -> bool:
    kind = frappe.db.get_value("Organization", organization_, "legal_entity_kind")
    return kind not in (None, "", "legal_entity")


def organization(doc) -> dict:
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou", "rnokpp",
                                                                  "proprietor_name", "legal_address", "phone",
                                                                  "email", "main_kved", "legal_entity_kind"],
                              as_dict=True) or {}
    is_fop = org.get("legal_entity_kind") not in (None, "", "legal_entity")
    setting = frappe.db.get_value("Reporting Setting", {"organization": doc.organization, "disabled": 0},
                                  ["tax_office_name", "tax_office_code"], as_dict=True) or {}
    address = org.get("legal_address") or ""
    zip_code = re.search(r"\b\d{5}\b", address)
    tin = org.get("rnokpp") if is_fop else (org.get("edrpou") or org.get("rnokpp"))
    return {"is_fop": is_fop,
            "proprietor_name": org.get("proprietor_name"),
            "HNAME": org.get("full_name") or org.get("title") or doc.organization,
            "HTIN": tin, "HLOC": address,
            "HZIP": zip_code.group(0) if zip_code else None, "HTEL": org.get("phone"), "HEMAIL": org.get("email"),
            "HSTI": setting.get("tax_office_name") or setting.get("tax_office_code") or doc.get("tax_office_code"),
            "HKVED": org.get("main_kved") if re.fullmatch(r"\d{2}\.\d{2}", org.get("main_kved") or "") else None}


def katottg(doc) -> str:
    """The code of КАТОТТГ of the place of the payer (line 032, HKATOTTG — required in the main form and 4ДФ). BeeOne
    keeps no field of it yet: a field `katottg` of the organization or of the filing setting when the site has one,
    else a code «UA…» written in the legal address."""
    for doctype, filters in (("Organization", doc.organization),
                             ("Reporting Setting", {"organization": doc.organization, "disabled": 0})):
        if frappe.get_meta(doctype).has_field("katottg"):
            value = frappe.db.get_value(doctype, filters, "katottg")
            if value:
                return value.strip()
    address = frappe.db.get_value("Organization", doc.organization, "legal_address") or ""
    found = re.search(r"UA\d{17}", address)
    if not found:
        raise XmlExportError(_("Не вказано код КАТОТТГ місцезнаходження організації (рядок 032 Розрахунку): заповніть "
                               "поле «Код КАТОТТГ» організації (UA і 17 цифр)"))
    return found.group(0)


def signers(organization_, org_info=None) -> dict:
    head, head_tin = staff.person(organization_, "head")
    buh, buh_tin = staff.person(organization_, "chief_accountant")
    if not (head and head_tin) and org_info and org_info.get("is_fop") and org_info.get("HTIN"):
        head = org_info.get("proprietor_name") or org_info.get("HNAME")
        head_tin = org_info.get("HTIN")
    if not (head and head_tin):
        raise XmlExportError(_("Не вказано керівника організації з РНОКПП (відповідальні особи): він підписує "
                               "Податковий розрахунок"))
    out = {"HKBOS": head_tin, "HBOS": head}
    if buh and buh_tin:
        out.update({"HKBUH": buh_tin, "HBUH": buh})
    return out


def fill_date(doc):
    """The day of the filling: D_FILL of the head (xml_export puts it in the flags), today otherwise."""
    flags = doc.get("flags") or {}
    return getdate(flags.get("xml_fill_date") or nowdate())


def _type(doc):
    return {TYPES.get(doc.get("report_type") or "original", "HZ"): True}


def _number(doc):
    """HNUM — the number of the розрахунок of the month: 1, a «звітний новий» goes on from the corrections."""
    if (doc.get("report_type") or "original") == "new_original":
        return int(doc.get("correction_number") or 1) + 1
    return 1


def _row_flag(doc, row=None):
    """Column «Ознака (0, 1)» of a table in a «звітний новий» / «уточнюючий» Розрахунок: 0 — the row is added, 1 — the
    row is removed (`row_flag` of the row: a row of the original the correction drops, or marked so by the user);
    in an original it is empty."""
    if doc.get("report_type") not in CORRECTIONS:
        return None
    return 1 if row is not None and row.get("row_flag") in (1, "1", True) else 0


def _live(rows):
    """The rows that are added (not the removed ones): only they are in the totals and the numbers of the persons."""
    return [r for r in rows if r.get("row_flag") not in (1, "1", True)]


def _sheets(rows):
    return max(1, math.ceil(len(rows) / blank.ROWS_PER_PAGE)) if rows else None


# ---------------------------------------------------------------- Д1


def _person_names(tin, full_name):
    person = frappe.db.get_value("Individual", {"tax_id": tin}, ["last_name", "first_name", "middle_name", "gender"],
                                 as_dict=True) if tin else None
    parts = (full_name or "").split()
    person = person or {}
    return (person.get("last_name") or (parts[0] if parts else ""),
            person.get("first_name") or (parts[1] if len(parts) > 1 else ""),
            person.get("middle_name") or (" ".join(parts[2:]) if len(parts) > 2 else ""),
            person.get("gender"))


def appendix_1(doc, month, rows, income) -> dict:
    """Д1 table 1: a row per insured person of the month — category, РНОКПП, the accrual type (9, КТН) and the month of
    the accrual (10), the name, the days of the temporary disability (12), without pay (13), in the labour relations
    (14) and of the maternity leave (15), the whole income (16), the base within the maximum (17), the difference to
    the minimum wage (18), the ЄСВ withheld (19) and accrued (20), the flags 21–24, the flag of the correction (25)."""
    if not rows:
        return {}
    month = getdate(month)
    columns = {name: {} for name in (
        "T1RXXXXG5", "T1RXXXXG6", "T1RXXXXG7S", "T1RXXXXG8", "T1RXXXXG9", "T1RXXXXG101", "T1RXXXXG102",
        "T1RXXXXG111S", "T1RXXXXG112S", "T1RXXXXG113S", "T1RXXXXG12", "T1RXXXXG13", "T1RXXXXG14", "T1RXXXXG15",
        "T1RXXXXG16", "T1RXXXXG17", "T1RXXXXG18", "T1RXXXXG19", "T1RXXXXG20", "T1RXXXXG21", "T1RXXXXG22",
        "T1RXXXXG23", "T1RXXXXG24", "T1RXXXXG25")}
    totals = {"G16": 0.0, "G17": 0.0, "G18": 0.0, "G19": 0.0, "G20": 0.0}
    service_people = {r.individual for r in special_service(doc.organization, month)}
    service_tins = {frappe.db.get_value("Individual", p, "tax_id") for p in service_people}
    rows = sorted(rows, key=lambda r: (r.get("full_name") or "", r.get("tin") or "", r.get("accrual_month") or "",
                                       int(r.get("accrual_type") or 0), str(r.get("ssc_category") or "")))
    with_days = {r.get("tin") for r in rows if "days_employed" in r}  # the rows of a generator already have the days
    for n, r in enumerate(rows, 1):
        tin = r.get("tin")
        if not tin:
            raise XmlExportError(_("Д1: у застрахованої особи {0} немає РНОКПП").format(r.get("full_name") or n))
        last, first, middle, gender = _person_names(tin, r.get("full_name"))
        base, accrued, withheld = flt(r.get("ssc_base"), 2), flt(r.get("ssc_accrued"), 2), flt(r.get("ssc_withheld"), 2)
        diff = flt(r.get("min_wage_diff"), 2)
        whole = flt(r["accrued"], 2) if "accrued" in r else flt((income.get(tin) or (0.0, None))[0], 2) or base
        kind = r.get("employment_type") or (income.get(tin) or (None, None))[1]
        accrual_month = getdate(f"{r['accrual_month']}-01") if r.get("accrual_month") else month
        days = r.get("days_employed")
        if days is None and tin not in with_days and not r.get("accrual_type"):
            days = blank._month_days(_key(month), tin, doc.organization)
        values = {"T1RXXXXG5": 1, "T1RXXXXG6": GENDER.get(gender), "T1RXXXXG7S": tin,
                  "T1RXXXXG8": int(r.get("ssc_category") or 1), "T1RXXXXG9": r.get("accrual_type"),
                  "T1RXXXXG101": accrual_month.month, "T1RXXXXG102": accrual_month.year,
                  "T1RXXXXG111S": last, "T1RXXXXG112S": first, "T1RXXXXG113S": middle or None,
                  "T1RXXXXG12": r.get("days_disability"), "T1RXXXXG13": r.get("days_unpaid"), "T1RXXXXG14": days,
                  "T1RXXXXG15": r.get("days_maternity"),
                  "T1RXXXXG16": _money(whole), "T1RXXXXG17": _money(base),
                  "T1RXXXXG18": _money(diff) if diff else None,
                  "T1RXXXXG19": _money(withheld), "T1RXXXXG20": _money(accrued),
                  # 21 — a work book: the main place of work only (the Порядок), 22 — part time, 23 — special service,
                  # 24 — a new work place
                  "T1RXXXXG21": 1 if kind in (None, "", "main") else 0, "T1RXXXXG22": int(kind == "part_time"),
                  "T1RXXXXG23": int(tin in service_tins),
                  "T1RXXXXG24": 0, "T1RXXXXG25": _row_flag(doc, r)}
        for name, value in values.items():
            if value not in (None, ""):
                columns[name][n] = value
        if _row_flag(doc, r) != 1:
            totals["G16"] += whole
            totals["G17"] += base
            totals["G18"] += diff
            totals["G19"] += withheld
            totals["G20"] += accrued
    out = {k: v for k, v in columns.items() if v}
    out.update({f"R01{k}": amount(v) for k, v in totals.items() if k != "G18" or v})
    return out


# ---------------------------------------------------------------- 4ДФ


def appendix_4(doc, rows) -> dict:
    """4ДФ розділ I: a row per person and income code — РНОКПП, the income accrued (3а) and paid (3), the PIT accrued
    (4а) and transferred (4), the military levy accrued (5а) and transferred (5), the income code (6), the dates of the
    hire (7) and the dismissal (8) within the month, the social benefit (9); the totals and the numbers of persons."""
    if not rows:
        return {}
    pairs = (("T1RXXXXG03A", "accrued"), ("T1RXXXXG03", "paid"), ("T1RXXXXG04A", "pit_accrued"),
             ("T1RXXXXG04", "pit_withheld"), ("T1RXXXXG5A", "military_levy_accrued"),
             ("T1RXXXXG5", "military_levy_withheld"))
    columns = {name: {} for name in ("T1RXXXXG02", *(p[0] for p in pairs), "T1RXXXXG05", "T1RXXXXG06D",
                                     "T1RXXXXG07D", "T1RXXXXG08", "T1RXXXXG09")}
    totals = {p[0]: 0.0 for p in pairs}
    rows = sorted(rows, key=lambda r: (str(r.get("income_code") or ""), r.get("full_name") or "", r.get("tin") or ""))
    for n, r in enumerate(rows, 1):
        if not r.get("tin"):
            raise XmlExportError(_("4ДФ: у фізичної особи {0} немає РНОКПП").format(r.get("full_name") or n))
        columns["T1RXXXXG02"][n] = str(r["tin"])
        for name, field in pairs:
            columns[name][n] = _money(r.get(field))
            if _row_flag(doc, r) != 1:
                totals[name] += flt(r.get(field))
        columns["T1RXXXXG05"][n] = int(r.get("income_code") or 101)
        for name, field in (("T1RXXXXG06D", "hire_date"), ("T1RXXXXG07D", "dismissal_date")):
            if r.get(field):
                columns[name][n] = getdate(r[field])
        if r.get("social_benefit_code"):
            columns["T1RXXXXG08"][n] = str(r["social_benefit_code"]).zfill(2)
        if _row_flag(doc, r) is not None:
            columns["T1RXXXXG09"][n] = _row_flag(doc, r)
    out = {k: v for k, v in columns.items() if v}
    out.update({name.replace("T1RXXXX", "R01"): amount(value) for name, value in totals.items()})
    by_code = lambda code: len({str(r["tin"]) for r in _live(rows) if str(r.get("income_code")) == code}) or None  # noqa: E731
    out.update({"R00G01I": by_code("101"), "R00G02I": by_code("102")})
    return out


def _appendix_4_counts(rows, version):
    """v10 only: the number of the rows (R02G01I), of the persons (R02G02I) and of the pages (R02G03I) of розділ I."""
    if version != "10" or not rows:
        return {}
    return {"R02G01I": len(rows), "R02G02I": len({str(r.get("tin")) for r in rows}), "R02G03I": _sheets(rows)}


# ---------------------------------------------------------------- Д5


def appendix_5(doc, moves) -> dict:
    """Д5 table: a row per hire / transfer / dismissal of the month — category (07), РНОКПП (08), the name (09), the
    start (10.1) or the end (10.2) of the relations, «переведено» (12), the profession and its code of КП (13, 14), the
    position (15), the order (16), the reason of the dismissal (17)."""
    if not moves:
        return {}
    names = ("T1RXXXXG5", "T1RXXXXG7", "T1RXXXXG8S", "T1RXXXXG91S", "T1RXXXXG92S", "T1RXXXXG93S", "T1RXXXXG101D",
             "T1RXXXXG102D", "T1RXXXXG12", "T1RXXXXG13S", "T1RXXXXG14S", "T1RXXXXG15S", "T1RXXXXG16S", "T1RXXXXG17S",
             "T1RXXXXG20")
    columns = {name: {} for name in names}
    for n, m in enumerate(moves, 1):
        person = frappe.db.get_value("Individual", m.get("individual"), ["tax_id", "full_name"], as_dict=True) \
            if m.get("individual") else None
        tin = (person or {}).get("tax_id")
        if not tin:
            raise XmlExportError(_("Д5: у працівника {0} немає РНОКПП").format(m.get("employee")))
        last, first, middle, _gender = _person_names(tin, (person or {}).get("full_name"))
        position = frappe.db.get_value("Position", m.get("position"), ["title", "kp_code"], as_dict=True) \
            if m.get("position") else None
        kp_code = (position or {}).get("kp_code") or ""
        civil = m.get("employment_type") == CIVIL
        day = getdate(m["effective_date"])
        values = {
            "T1RXXXXG5": 1, "T1RXXXXG7": D5_CATEGORY.get(m.get("employment_type"),
                                                               2 if m.get("employment_type") == "part_time" else 1), "T1RXXXXG8S": tin,
            "T1RXXXXG91S": last, "T1RXXXXG92S": first, "T1RXXXXG93S": middle or None,
            "T1RXXXXG101D": day if m["operation"] in ("hire", "transfer") else None,
            "T1RXXXXG102D": day if m["operation"] == "dismissal" else None,
            "T1RXXXXG12": None if civil else int(m["operation"] == "transfer"),
            "T1RXXXXG13S": None if civil else (position or {}).get("title"),
            "T1RXXXXG14S": kp_code if not civil and re.fullmatch(
                r"([1-9][0-9]{3}(\.[1-9])?)|(0[1-3][0-9]{2}(\.[1-9])?)", kp_code) else None,
            "T1RXXXXG15S": None if civil else (position or {}).get("title"),
            "T1RXXXXG16S": _("Наказ № {0} від {1}").format(m["document"], staff.day(m["posting_date"])),
            "T1RXXXXG17S": m.get("dismissal_reason") if m["operation"] == "dismissal" else None,
            "T1RXXXXG20": _row_flag(doc),
        }
        for name, value in values.items():
            if value not in (None, ""):
                columns[name][n] = value
    return {k: v for k, v in columns.items() if v}


# ---------------------------------------------------------------- the main form


def _staff_numbers(doc, month, ssc, version) -> dict:
    """The numbers of the staff of the month (in whole persons): the average number, the number on the end of the month
    (v10), the insured persons with a wage of Д1 and of them women / men (v10), the employer flag (R091 / R081)."""
    _on_end, average, listed = blank._staff(doc.organization, getdate(month))
    insured = {r.get("tin") for r in _live(ssc) if r.get("tin")}
    if version == "10":
        genders = [_person_names(tin, None)[3] for tin in insured]
        return {"R091G3": True, "R101G3": average or None, "R102G3": listed or None, "R103G3": len(insured) or None,
                "R106G3": sum(1 for g in genders if g == "female") or None,
                "R107G3": sum(1 for g in genders if g == "male") or None}
    return {"R081G3": True, "R091G3": average or None, "R092G3": len(insured) or None}


def _income(ssc, accrued) -> list[tuple[float, str | None]]:
    """[(the whole income, employment type)] of the added rows of Д1: the row of the top-up to the minimum base has no
    income of its own."""
    return [(0.0 if r.get("min_wage_diff") else
             flt(r.get("accrued") if "accrued" in r else (accrued.get(r.get("tin")) or (0.0, None))[0])
             or flt(r.get("ssc_base")),
             r.get("employment_type") or (accrued.get(r.get("tin")) or (None, None))[1]) for r in _live(ssc)]


def _section_1(d1, income_rows) -> dict:
    """Розділ I from Д1: the income (1 = 1.1 wage + 1.2 civil contracts, = Д1 column 16), the base within the maximum
    (2 = 2.1 at 22 %, = column 17), the ЄСВ accrued (3 = 3.1, = column 20) and to pay (7 = 3)."""
    salary, civil = 0.0, 0.0
    for whole, kind in income_rows:
        if kind == CIVIL:
            civil += whole
        else:
            salary += whole
    base, ssc = flt(d1.get("R01G17")), flt(d1.get("R01G20"))
    disability_rows = [n for n, c in d1.get("T1RXXXXG8", {}).items() if int(c) in (2, 36, 43)]
    disabled_base = sum(flt(d1.get("T1RXXXXG17", {}).get(n)) for n in disability_rows)
    disabled_ssc = sum(flt(d1.get("T1RXXXXG20", {}).get(n)) for n in disability_rows)
    return {"R0101G3": amount(salary + civil), "R01011G3": amount(salary), "R01012G3": amount(civil),
            "R0102G3": amount(base), "R01021G3": amount(base - disabled_base),
            "R01022G3": amount(disabled_base), "R0103G3": amount(ssc),
            "R01031G3": amount(ssc - disabled_ssc), "R01032G3": amount(disabled_ssc),
            "R0107G3": amount(ssc)}


def _back_link(doc, c_doc, version):
    return {"LINKED_DOCS": {"DOC": [{
        "NUM": 1, "TYPE": 2, "C_DOC": c_doc, "C_DOC_SUB": MAIN, "C_DOC_VER": version,
        "C_DOC_TYPE": xml_export.DOC_TYPES.get(doc.get("report_type") or "original", 0), "C_DOC_CNT": 1,
        "C_DOC_STAN": 1, "FILENAME": xml_export.file_name(doc, Document(c_doc, MAIN, version, {}))}]}}


def documents_quarter(doc) -> list[Document]:
    """The quarterly package of FOP (F05 v11): main form with 3 month columns, plus Д1 and 4ДФ per month with rows."""
    months = months_of(doc)
    if len(months) != 3:
        year = int(doc.get("year") or getdate(doc.period_to).year)
        q = int(doc.get("period_number") or (getdate(doc.period_to).month - 1) // 3 + 1)
        months = [date(year, 3 * q - 2 + k, 1) for k in range(3)]
    version = version_of(months[0])
    if version == "10":
        raise XmlExportError(_("Квартальний пакет ФОП (F05 v11) формується з III кварталу 2026 року"))
    org = organization(doc)
    if not org["HZIP"]:
        raise XmlExportError(_("У юридичній адресі організації немає поштового індексу (5 цифр)"))
    sign = signers(doc.organization, org)
    fill = fill_date(doc)
    c_doc = "F05"
    year = int(doc.get("year") or months[0].year)
    quarter = int(doc.get("period_number") or (months[0].month - 1) // 3 + 1)
    common = {**_type(doc), "HZY": year, "HZKV": quarter, "HNAME": org["HNAME"], "HTIN": org["HTIN"]}
    footer = {"HFILL": fill, **sign}
    place_katottg = katottg(doc)

    body = {**common, "HNUM": _number(doc), "HKATOTTG": place_katottg, "HLOC": org["HLOC"], "HZIP": org["HZIP"],
            "HTEL": org["HTEL"], "HEMAIL": org["HEMAIL"], "HSTI": org["HSTI"], "HKVED": org["HKVED"],
            "R081G3": True}
    appendices = []
    d1_cnt, d4_cnt, d1_sheets, d4_sheets = 0, 0, 0, 0
    quarter_moves, d6_cnt, d6_sheets = [], 0, 0
    has_any = False

    for idx, month in enumerate(months, 1):
        col = idx + 2  # G3, G4, G5
        ssc, pit = ssc_rows(doc, month), pit_rows(doc, month)
        moves, service = labour_moves(doc.organization, month), special_service(doc.organization, month)
        quarter_moves.extend(moves)
        if ssc or pit or moves or service:
            has_any = True
        accrued = accrued_income(doc.organization, month)
        d1 = appendix_1(doc, month, ssc, accrued)
        d4 = appendix_4(doc, pit)
        d6 = appendix_6(doc, service)
        if d6:
            d6_cnt += 1
            d6_sheets += _sheets(service) or 0
            appendices.append((D6, d6_cnt, {**common, "HNM": idx, "HNUM1": d6_cnt, **d6, **footer},
                               _("Додаток Д6")))
        if d1:
            d1_cnt += 1
            d1_sheets += _sheets(ssc) or 0
            appendices.append((D1, d1_cnt, {**common, "HNM": idx, "HNUM1": d1_cnt, **d1, **footer},
                               _("Додаток Д1")))
        if d4:
            d4_cnt += 1
            d4_sheets += _sheets(pit) or 0
            appendices.append((D4, d4_cnt, {**common, "HNM": idx, "HNUM": _number(doc), "HKATOTTG": place_katottg,
                                            **d4, **footer}, _("Додаток 4ДФ")))
        _on_end, average, _listed = blank._staff(doc.organization, month)
        insured = {r.get("tin") for r in _live(ssc) if r.get("tin")}
        if average:
            body[f"R091G{col}"] = average
        if insured:
            body[f"R092G{col}"] = len(insured)
        income = _income(ssc, accrued)
        for key, value in _section_1(d1, income).items():
            if value not in (None, ""):
                body[f"{key[:-2]}G{col}"] = value

    if not has_any:
        raise XmlExportError(_("За {0} квартал {1} немає нарахувань для Податкового розрахунку").format(quarter, year))
    if d1_cnt:
        body.update({"R061G3": True, "R061G4": d1_sheets})
    if d4_cnt:
        body.update({"R062G3": True, "R062G4": d4_sheets})
    if quarter_moves:
        appendices.append((D5, 1, {**common, "HNUM1": 1, **appendix_5(doc, quarter_moves), **footer}, _("Додаток Д5")))
        body.update({"R063G3": True, "R063G4": _sheets(quarter_moves)})
    if d6_cnt:
        body.update({"R064G3": True, "R064G4": d6_sheets})
    body.update(footer)

    main = Document(c_doc, MAIN, version, body, title=_("Податковий розрахунок"))
    back = _back_link(doc, c_doc, version)
    return [main] + [Document(c_doc, sub, version, data, title=title, c_doc_cnt=cnt, head=back)
                     for sub, cnt, data, title in appendices]


def documents(doc) -> list[Document]:
    """The package of the month (or quarter for FOP): the main form, then Д1, 4ДФ, Д5 when they have rows."""
    if _quarterly(doc):
        return documents_quarter(doc)
    org = organization(doc)
    month = _month(doc)
    version = version_of(month)
    c_doc = "F05" if org["is_fop"] else C_DOC
    sign = signers(doc.organization, org)
    fill = fill_date(doc)
    ssc, pit, moves = ssc_rows(doc, month), pit_rows(doc, month), labour_moves(doc.organization, month)
    service = special_service(doc.organization, month)
    if not (ssc or pit or moves or service):
        raise XmlExportError(_("За {0} немає нарахувань для Податкового розрахунку").format(month.strftime("%m.%Y")))
    common = {**_type(doc), "HZY": month.year, "HZM": month.month, "HNAME": org["HNAME"], "HTIN": org["HTIN"]}
    footer = {"HFILL": fill, **sign}

    accrued = accrued_income(doc.organization, month)
    d1 = appendix_1(doc, month, ssc, accrued)
    d4 = appendix_4(doc, pit)
    d5 = appendix_5(doc, moves)
    d6 = appendix_6(doc, service)
    appendices = []
    if d1:
        appendices.append((D1, {**common, **d1, **footer}, _("Додаток Д1"), ssc, "R061"))
    if d4:
        place = {"HNUM": _number(doc), "HKATOTTG": katottg(doc)}
        appendices.append((D4, {**common, **place, **d4, **_appendix_4_counts(pit, version), **footer},
                           _("Додаток 4ДФ"), pit, "R064"))
    if d5:
        appendices.append((D5, {**common, **d5, **footer}, _("Додаток Д5"), moves, "R065"))
    if d6:
        appendices.append((D6, {**common, **d6, **footer}, _("Додаток Д6"), service, "R066"))

    income = _income(ssc, accrued)
    if not org["HZIP"]:
        raise XmlExportError(_("У юридичній адресі організації немає поштового індексу (5 цифр)"))
    body = {**common, "HNUM": _number(doc), "HKATOTTG": katottg(doc), "HLOC": org["HLOC"], "HZIP": org["HZIP"],
            "HTEL": org["HTEL"], "HEMAIL": org["HEMAIL"], "HSTI": org["HSTI"], "HKVED": org["HKVED"]}
    for _sub, _data, _title, rows, line in appendices:
        body.update({f"{line}G3": True, f"{line}G4": _sheets(rows)})
    body.update(_staff_numbers(doc, month, ssc, version))
    body.update(_section_1(d1, income))
    body.update(footer)

    main = Document(c_doc, MAIN, version, body, title=_("Податковий розрахунок"))
    back = _back_link(doc, c_doc, version)
    out = [main]
    out += [Document(c_doc, sub, version, data, title=title, head=back) for sub, data, title, _r, _l in appendices]
    return out
