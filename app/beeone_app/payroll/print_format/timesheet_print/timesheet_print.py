# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print form П-12 «Табель обліку робочого часу» (`timesheet_print`) of Timesheet (ZAR-043).

Source of truth: docs/зарплата/табель.md, "Друковані форми". Regulated form (наказ Мінстату від 05.12.2008 № 489):
always Ukrainian, the texts do not depend on the user's language and are not translated.
"""

import frappe
from frappe.utils import flt, formatdate, get_last_day, getdate

from beeone_app.company.responsible import get_responsible
from beeone_app.payroll.employee_history import state_on

MARK_CODES = {
    "worked": "Я",
    "day_off": "В",
    "vacation": "О",
    "sick": "Б",
    "business_trip": "К",
    "absent": "П",
    "idle": "Пр",
}


def _hours(value):
    value = flt(value)
    return str(int(value)) if value == int(value) else f"{value:g}".replace(".", ",")


def _cell(day):
    code = MARK_CODES.get(day.mark) or ""
    if day.mark == "worked" and flt(day.hours):
        return f"{code} {_hours(day.hours)}"
    return code


def _employee(name, on_date):
    values = frappe.db.get_value("Employee", name, ["employee_number", "title", "individual"], as_dict=True) or {}
    full_name = frappe.db.get_value("Individual", values.get("individual"), "full_name") if values.get("individual") else None
    state = state_on(name, on_date) or {}
    position = frappe.db.get_value("Position", state["position"], "title") if state.get("position") else ""
    return {
        "name": full_name or values.get("title") or name,
        "number": values.get("employee_number") or "",
        "position": position or "",
    }


def _signer(doc, kind):
    found = get_responsible(doc.organization, kind, doc.posting_date) or {}
    return {"name": found.get("person_name") or "", "position": found.get("position_name") or ""}


def timesheet_print_context(doc):
    """Jinja method (hooks.py `jinja`): header, columns 1…N of the month, a row per employee, totals, signatures."""
    month_start = getdate(doc.period_month).replace(day=1)
    month_end = get_last_day(month_start)
    columns = list(range(1, month_end.day + 1))

    by_employee = {}
    for row in doc.days:
        if row.employee and row.work_date:
            by_employee.setdefault(row.employee, {})[getdate(row.work_date).day] = row

    rows = []
    for employee, days in by_employee.items():
        info = _employee(employee, month_end)
        worked_days = sum(1 for d in days.values() if d.mark == "worked" and flt(d.hours) > 0)
        rows.append({
            "employee_name": info["name"],
            "employee_number": info["number"],
            "position": info["position"],
            "cells": [_cell(days[n]) if n in days else "" for n in columns],
            "worked_days": worked_days,
            "hours": _hours(sum(flt(d.hours) for d in days.values())),
            "overtime": _hours(sum(flt(d.overtime_hours) for d in days.values())),
        })

    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou"], as_dict=True) or {}
    department = frappe.db.get_value("Business Unit", doc.department, "title") if doc.department else ""

    responsible = {"name": "", "position": ""}
    if doc.get("responsible"):
        person = _employee(doc.responsible, month_end)
        responsible = {"name": person["name"], "position": person["position"]}

    return {
        "organization": org.get("full_name") or org.get("title") or doc.organization,
        "edrpou": org.get("edrpou") or "",
        "department": department or "",
        "period": formatdate(month_start, "MM.yyyy"),
        "number": doc.get("number") or doc.name,
        "date": formatdate(doc.posting_date, "dd.mm.yyyy") if doc.posting_date else "",
        "columns": columns,
        "rows": rows,
        "total_hours": _hours(doc.total_hours),
        "responsible": responsible,
        "head": _signer(doc, "head"),
    }
