# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Electronic sick leaves of the Pension Fund (T-2594): the import of ЕЛН into «Лікарняний» and the data of
«Заява-розрахунок» for the PFU web portal.

Source of truth: docs/зарплата/лікарняний.md, «Імпорт ЕЛН з порталу ПФУ» and «Дані заяви-розрахунку для порталу ПФУ».
The import reads the file «export.xml» of the portal (Листки непрацездатності → «Вивантажити дані ЛН») or the same
records as JSON; one draft Sick Leave per ЕЛН, an ЕЛН already in BeeOne is skipped.
"""

import json
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from beeone_app.payroll.print_format.absence_forms import SICK_KINDS

FACILITY_TAGS = ("HOSPITAL_NAME", "HOSP_NAME", "ZOZ_NAME", "MED_ORG_NAME", "MEDICAL_FACILITY", "LPU_NAME")
# T-3032: the key of the primary certificate in the record of a continuation (the portal names it differently by export)
PRIMARY_TAGS = ("WIC_PREV_NUM", "WIC_PRIMARY_NUM", "PREV_WIC_NUM", "WIC_PARENT_NUM", "WIC_FIRST_NUM")
FORMAT_VERSION = "beeone-pfu-claim/1"


def _date(value):
    value = (value or "").strip()
    if not value:
        return None
    for pattern in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(value[:10], pattern).date()
        except ValueError:
            continue
    raise ValueError(value)


def sick_kind(cause):
    """The kind of the sick leave by the name of the cause of incapacity (WIC_CD_Name); None — not a Sick Leave kind
    of BeeOne (care for a sick person, quarantine, prosthetics…), the accountant enters it by hand."""
    text = (cause or "").lower().replace("’", "'")
    if "вагітн" in text or "полог" in text:
        return "maternity"
    if "виробництв" in text and ("не пов'язан" in text or "невиробнич" in text or "побут" in text):
        return "injury"
    if "нещасн" in text or "професійн" in text:
        return "work_injury"
    if "травм" in text:
        return "injury"
    if "захвор" in text and "догляд" not in text:
        return "illness"
    return None


def _records_xml(content):
    if "<!DOCTYPE" in content[:2048].upper() or "<!ENTITY" in content.upper():
        raise ValueError("doctype")
    root = ET.fromstring(content)
    for element in root.iter():
        if element.find("WIC_NUM") is not None:
            yield {child.tag: (child.text or "").strip() for child in element}
        elif element.get("WIC_NUM"):
            yield {key: (value or "").strip() for key, value in element.attrib.items()}


def parse(content):
    """The ЕЛН records of the file: a list of dicts with the portal's keys (WIC_NUM, WIC_DT_BEGIN…)."""
    try:
        if isinstance(content, bytes):
            content = content.decode("utf-8-sig")
        content = content.lstrip("﻿").strip()
        if content.startswith("<"):
            records = list(_records_xml(content))
        else:
            data = json.loads(content)
            if isinstance(data, dict):
                data = next((v for v in data.values() if isinstance(v, list)), [data])
            records = [{str(k): ("" if v is None else str(v)).strip() for k, v in row.items()} for row in data if isinstance(row, dict)]
    except (UnicodeError, ValueError, ET.ParseError):
        frappe.throw(_("Невірний файл ЕЛН: очікується export.xml порталу ПФУ або JSON з полями WIC_NUM, WIC_DT_BEGIN, WIC_DT_END"))
    if not records:
        frappe.throw(_("У файлі немає жодного ЕЛН"))
    return records


def _employee(organization, tax_id, day):
    individuals = frappe.get_all("Individual", filters={"tax_id": tax_id}, pluck="name")
    if not individuals:
        return None, _("Фізособу з РНОКПП {0} не знайдено").format(tax_id)
    rows = frappe.get_all("Employee", filters={"organization": organization, "individual": ["in", individuals],
                                               "hire_date": ["<=", day]},
                          fields=["name", "dismissal_date"])
    rows = [r for r in rows if not r.dismissal_date or getdate(r.dismissal_date) >= day]
    if not rows:
        return None, _("Працівника з РНОКПП {0} в організації на {1} не знайдено").format(tax_id, day.strftime("%d.%m.%Y"))
    if len(rows) > 1:
        return None, _("Кілька працівників з РНОКПП {0}: створіть лікарняний вручну").format(tax_id)
    return rows[0].name, None


def _comment(record):
    parts = []
    if record.get("WIC_CASE_NUM"):
        parts.append(_("Випадок непрацездатності № {0}").format(record["WIC_CASE_NUM"]))
    if record.get("WIC_CD") or record.get("WIC_CD_Name"):
        parts.append(_("Причина: {0}").format(" ".join(filter(None, (record.get("WIC_CD"), record.get("WIC_CD_Name"))))))
    if record.get("VIOLATION_EXTENSION") not in (None, "", "0", "false", "N", "Н"):
        parts.append(_("Позначка порушення режиму: {0}").format(record["VIOLATION_EXTENSION"]))
    if record.get("SIGN_ANLK_NARKOTIK_INTOXICATION") not in (None, "", "0", "false", "N", "Н"):
        parts.append(_("Позначка сп'яніння: {0}").format(record["SIGN_ANLK_NARKOTIK_INTOXICATION"]))
    return _("Імпортовано з ЕЛН ПФУ") + (". " + "; ".join(parts) if parts else "")


def _create(organization, record):
    number = record.get("WIC_NUM") or ""
    if not number or len(number) > 40:
        return None, _("Немає номера ЕЛН")
    if frappe.db.exists("Sick Leave", {"certificate_number": number, "docstatus": ["<", 2]}):
        return None, _("ЕЛН уже є в BeeOne")
    try:
        date_from, date_to = _date(record.get("WIC_DT_BEGIN")), _date(record.get("WIC_DT_END"))
    except ValueError:
        return None, _("Невірна дата ЕЛН")
    if not date_from or not date_to:
        return None, _("ЕЛН не закрито: немає дати закінчення")
    kind = sick_kind(record.get("WIC_CD_Name"))
    if not kind:
        return None, _("Причину «{0}» лікарняний BeeOne не підтримує: оформіть вручну").format(record.get("WIC_CD_Name") or record.get("WIC_CD") or "")
    tax_id = record.get("NP_NUMIDENT") or ""
    if not re.fullmatch(r"[0-9]{10}", tax_id):
        return None, _("Немає РНОКПП застрахованої особи")
    employee, reason = _employee(organization, tax_id, date_from)
    if not employee:
        return None, reason
    primary = next((record[t] for t in PRIMARY_TAGS if record.get(t) and record[t] != number), "")
    if len(primary) > 40:
        return None, _("Невірний номер первинного листка")
    facility = next((record[t] for t in FACILITY_TAGS if record.get(t)), "")
    doc = frappe.get_doc({
        "doctype": "Sick Leave",
        "organization": organization,
        "employee": employee,
        "posting_date": nowdate(),
        "sick_kind": kind,
        "certificate_number": number,
        "medical_facility": facility[:200],
        "primary_certificate_number": primary,
        "date_from": date_from,
        "date_to": date_to,
        "comment": _comment(record),
    })
    frappe.db.savepoint("pfu_eln_import")
    try:
        doc.insert()
    except frappe.ValidationError as error:
        frappe.db.rollback(save_point="pfu_eln_import")
        frappe.clear_messages()
        return None, str(error) or _("Не вдалося створити лікарняний")
    return doc.name, None


def import_records(organization, records):
    """The drafts of Sick Leave by the ЕЛН records; the result lists the created and the skipped ЕЛН with the reason."""
    frappe.has_permission("Sick Leave", "create", throw=True)
    frappe.get_doc("Organization", organization).check_permission("read")
    created, skipped = [], []
    # a continuation is created after its primary sheet, which may be in the same file
    def begin(record):
        try:
            return _date(record.get("WIC_DT_BEGIN")) or date.min
        except ValueError:
            return date.min  # an unparsable date goes first and is skipped by _create

    for record in sorted(records, key=begin):
        name, reason = _create(organization, record)
        if name:
            created.append({"certificate": record.get("WIC_NUM"), "name": name})
        else:
            skipped.append({"certificate": record.get("WIC_NUM") or "", "reason": reason})
    return {"created": created, "skipped": skipped}


@frappe.whitelist()
def import_eln(organization, file_url):
    """«Імпорт ЕЛН з ПФУ» of the Sick Leave list: a private file uploaded by the user."""
    file = frappe.get_doc("File", {"file_url": file_url})
    file.check_permission("read")
    return import_records(organization, parse(file.get_content()))


def _iso(value):
    return getdate(value).isoformat() if value else None


def claim(doc):
    """The data of «Заява-розрахунок» of one posted sick leave, in the order of the print (dates YYYY-MM-DD)."""
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou"], as_dict=True) or {}
    individual = frappe.db.get_value("Employee", doc.employee, "individual")
    person = (frappe.db.get_value("Individual", individual, ["last_name", "first_name", "middle_name", "full_name", "tax_id"],
                                  as_dict=True) if individual else None) or frappe._dict()
    return {
        "document": doc.name,
        "certificate_number": doc.certificate_number or "",
        "insurer_edrpou": org.get("edrpou") or "",
        "insurer_name": org.get("full_name") or org.get("title") or doc.organization,
        "tax_id": person.tax_id or "",
        "last_name": person.last_name or "",
        "first_name": person.first_name or "",
        "middle_name": person.middle_name or "",
        "full_name": person.full_name or "",
        "sick_kind": doc.sick_kind,
        "sick_kind_name": SICK_KINDS.get(doc.sick_kind, ""),
        "medical_facility": doc.get("medical_facility") or "",
        "date_from": _iso(doc.date_from),
        "date_to": _iso(doc.date_to),
        "days": doc.days or 0,
        "insurance_years": doc.insurance_years or 0,
        "percent": doc.percent or 0,
        "period_from": _iso(doc.period_from),
        "period_to": _iso(doc.period_to),
        "total_earnings": float(doc.total_earnings or 0),
        "total_days": doc.total_days or 0,
        "average_daily": float(doc.average_daily or 0),
        "employer_days": doc.employer_days or 0,
        "employer_amount": float(doc.employer_amount or 0),
        "fund_days": doc.fund_days or 0,
        "fund_amount": float(doc.fund_amount or 0),
        "pfu_status": doc.pfu_status or "",
    }


@frappe.whitelist()
def claim_data(names):
    """«Дані для порталу ПФУ»: the posted sick leaves with days of the fund; returns the UTF-8 JSON file to save."""
    if isinstance(names, str):
        names = json.loads(names) if names.startswith("[") else [names]
    claims = []
    for name in names:
        doc = frappe.get_doc("Sick Leave", name)
        doc.check_permission("read")
        if doc.docstatus != 1:
            frappe.throw(_("Лікарняний {0} не проведено").format(name))
        if not (doc.fund_days or 0) > 0:
            frappe.throw(_("Лікарняний {0} не має днів за рахунок ПФУ").format(name))
        claims.append(claim(doc))
    if not claims:
        frappe.throw(_("Немає лікарняних для заяви-розрахунку"))
    content = json.dumps({"format": FORMAT_VERSION, "created": date.today().isoformat(), "claims": claims},
                         ensure_ascii=False, indent=1)
    return {"filename": f"pfu-claims-{date.today().isoformat()}.json", "content": content}
