# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Штатний розпис» (T-2595): the staff units in force on a date, the occupied ones and the vacancies.

Source of truth: docs/зарплата/штатний-розпис.md («Контроль кількості ставок»), звіт-вакансії.md. The staffing table
on a date is the posted Staffing Table of the organization with the latest effective date not after it; the occupied
units are the employees working on the date by the HR records (one unit each, civil contracts excluded).
"""

from collections import Counter

import frappe
from frappe import _
from frappe.utils import flt, formatdate, getdate

DOCTYPE = "Staffing Table"
NOT_STAFF = "civil_contract"


def _date(value):
    return formatdate(value, "dd.mm.yyyy") if value else ""


def _title(doctype, name):
    return (frappe.db.get_value(doctype, name, "title") if name else None) or name or ""


def key(department, position):
    return (department or None, position or None)


def table_on(organization, on_date):
    """Name of the staffing table in force on the date, or None."""
    found = frappe.get_all(
        DOCTYPE,
        filters={"organization": organization, "docstatus": 1, "effective_date": ["<=", getdate(on_date)]},
        fields=["name"],
        order_by="effective_date desc, posting_date desc, creation desc",
        limit=1,
        ignore_permissions=True,
    )
    return found[0].name if found else None


def positions_on(organization, on_date):
    """(document, effective date, {(department, position): {staff_units, salary, salary_max}}) in force on the date;
    (None, None, {}) when no staffing table is approved yet."""
    name = table_on(organization, on_date)
    if not name:
        return None, None, {}
    rows = {}
    for row in frappe.get_all(
        "Staffing Table Row",
        filters={"parent": name, "parenttype": DOCTYPE},
        fields=["department", "position", "staff_units", "salary", "salary_max"],
        order_by="idx asc",
        ignore_permissions=True,
    ):
        rows[key(row.department, row.position)] = {
            "staff_units": flt(row.staff_units, 2), "salary": flt(row.salary, 2), "salary_max": flt(row.salary_max, 2)}
    return name, frappe.db.get_value(DOCTYPE, name, "effective_date"), rows


def occupied_on(organization, on_date, exclude=()):
    """Counter {(department, position): employees} working on the date in the organization by the HR records."""
    employees = [e for e in frappe.get_all("Employee", filters={"organization": organization}, pluck="name",
                                           ignore_permissions=True) if e not in set(exclude)]
    if not employees:
        return Counter()
    last = {}
    for row in frappe.get_all(
        "Employee History",
        filters={"employee": ["in", employees], "period": ["<=", getdate(on_date)]},
        fields=["employee", "is_working", "department", "position", "employment_type"],
        order_by="period asc, creation asc",
        ignore_permissions=True,
    ):
        last[row.employee] = row
    return Counter(
        key(row.department, row.position) for row in last.values()
        if row.is_working and row.employment_type != NOT_STAFF and row.position
    )


def hr_document_warnings(doc):
    """Warnings of a hire / transfer order whose rows take more staff units than the staffing table in force on the
    date of the row (кадрове-переміщення.md, «Перевірки»): the posting goes on."""
    if doc.get("operation_kind") not in ("hire", "transfer"):
        return []
    in_doc = [r.employee for r in doc.get("employees") or [] if r.get("employee")]
    by_date: dict = {}
    for row in doc.get("employees") or []:
        if not row.get("employee") or not row.get("position") or row.get("employment_type") == NOT_STAFF:
            continue
        day = getdate(row.get("effective_date") or doc.posting_date)
        by_date.setdefault(day, Counter())[key(row.get("department"), row.position)] += 1
    warnings = []
    for day, wanted in sorted(by_date.items()):
        name, effective, units = positions_on(doc.organization, day)
        if not name:
            continue
        occupied = occupied_on(doc.organization, day, exclude=in_doc)
        for pair, count in wanted.items():
            department, position = _title("Business Unit", pair[0]), _title("Position", pair[1])
            if pair not in units:
                warnings.append(_("Посади „{0}“ у підрозділі „{1}“ немає в штатному розписі з {2}").format(
                    position, department, _date(effective)))
                continue
            total = occupied[pair] + count
            if total > units[pair]["staff_units"]:
                warnings.append(_("Перевищення штатного розпису: {0} / {1} — ставок {2}, буде зайнято {3}").format(
                    department, position, _units(units[pair]["staff_units"]), total))
    return warnings


def _units(value):
    value = flt(value, 2)
    return str(int(value)) if value == int(value) else f"{value:.2f}".rstrip("0").replace(".", ",")


def warn_hr_document(doc):
    """Posting of Hire Transfer Dismissal: show the staffing warnings (orange message), never stop the posting."""
    warnings = hr_document_warnings(doc)
    for message in warnings:
        frappe.msgprint(message, indicator="orange", title=_("Штатний розпис"))
    return warnings


def vacancies(organization, on_date, department=None, vacant_only=True):
    """Rows of the report «Вакансії»: the pairs of the staffing table in force on the date (and the occupied pairs
    out of it with 0 units), their units, occupied, vacant (negative: over the staffing table)."""
    name, _effective, units = positions_on(organization, on_date)
    if not name:
        return None, []
    occupied = occupied_on(organization, on_date)
    pairs = list(units) + [p for p in occupied if p not in units]
    rows = []
    for pair in pairs:
        if department and pair[0] != department:
            continue
        plan = units.get(pair) or {"staff_units": 0.0, "salary": 0.0, "salary_max": 0.0}
        vacant = flt(plan["staff_units"] - occupied[pair], 2)
        if vacant_only and vacant <= 0:
            continue
        rows.append({
            "department": pair[0], "position": pair[1], "staff_units": plan["staff_units"],
            "occupied": occupied[pair], "vacant": vacant, "salary": plan["salary"], "salary_max": plan["salary_max"],
            "staffing_table": name,
        })
    rows.sort(key=lambda r: (_title("Business Unit", r["department"]), _title("Position", r["position"])))
    return name, rows
