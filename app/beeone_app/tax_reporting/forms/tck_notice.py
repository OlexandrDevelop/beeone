# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE
"""Printed military-accounting reports for the territorial recruitment centre."""

import frappe
from frappe.utils import getdate

from beeone_app.tax_reporting.forms import common as c

MILITARY = ("liable", "conscript", "reservist")


def _events(organization, date_from, date_to):
    rows = frappe.db.sql(
        """select h.name as document, h.posting_date, e.effective_date, e.employee, e.position,
                  h.operation_kind
           from `tabHire Transfer Dismissal Employee` e
           join `tabHire Transfer Dismissal` h on h.name = e.parent
          where h.docstatus = 1 and h.operation_kind in ('hire', 'dismissal')
            and h.organization = %s
            and coalesce(e.effective_date, h.posting_date) between %s and %s
          order by coalesce(e.effective_date, h.posting_date), h.name, e.idx""",
        (organization, getdate(date_from), getdate(date_to)), as_dict=True)
    out = []
    for row in rows:
        individual = frappe.db.get_value("Employee", row.employee, "individual")
        person = frappe.db.get_value(
            "Individual", individual,
            ["full_name", "birth_date", "tax_id", "military_status", "military_rank", "military_specialty",
             "military_document"], as_dict=True) if individual else None
        if not person or person.military_status not in MILITARY:
            continue
        out.append({
            "full_name": person.full_name or row.employee,
            "birth_date": str(person.birth_date or ""),
            "tax_id": person.tax_id or "",
            "military_rank": person.military_rank or "",
            "military_specialty": person.military_specialty or "",
            "military_document": person.military_document or "",
            "event": "прийнято" if row.operation_kind == "hire" else "звільнено",
            "event_date": str(row.effective_date or row.posting_date),
            "position": frappe.db.get_value("Position", row.position, "title") if row.position else "",
            "source_type": "Hire Transfer Dismissal", "source": row.document,
        })
    return out


def _headcount(filters):
    on_date = getdate(filters.date_to)
    employees = c.employees_on(filters.organization, on_date)
    people = []
    for employee in employees:
        if employee.individual:
            person = frappe.db.get_value("Individual", employee.individual,
                                        ["military_status", "is_reserved", "reserved_until"], as_dict=True)
            people.append(person or {})
    military = [p for p in people if p.get("military_status") in ("liable", "reservist")]
    reserved = [p for p in military if p.get("is_reserved") and
                (not p.get("reserved_until") or getdate(p.get("reserved_until")) >= on_date)]
    conscripts = [p for p in people if p.get("military_status") == "conscript"]
    return {"1": len(people), "2": len(military), "3": len(reserved), "4": len(conscripts)}


def execute(filters=None):
    f = frappe._dict(filters or {})
    if f.report_kind == "military_headcount":
        values = _headcount(f)
        titles = {"1": "Усього працюючих", "2": "З них військовозобов'язаних",
                  "3": "З них заброньованих", "4": "Призовників"}
        return c.COLUMNS, [c.line(code, titles[code], values[code]) for code in values]
    events = _events(f.organization, f.date_from, f.date_to)
    return c.COLUMNS, [c.line("1", "Кількість повідомлених подій", len(events))], events


def build_appendices(filters=None):
    f = frappe._dict(filters or {})
    return {"ТЦК": _events(f.organization, f.date_from, f.date_to)} if f.report_kind == "tck_hire_notice" else {}


def run_controls(filters=None):
    f = frappe._dict(filters or {})
    if f.report_kind == "military_headcount":
        return []
    events = _events(f.organization, f.date_from, f.date_to)
    missing = [r["full_name"] for r in events if not r["military_document"]]
    return [c.check("ВОО-1", "Військово-обліковий документ заповнено", not missing,
                    ", ".join(missing[:10])),
            c.check("ВОО-2", "У періоді є прийняті або звільнені військовозобов'язані", bool(events),
                    "Подій за період немає", warning=True)]
