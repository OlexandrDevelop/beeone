# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Employee list, pick form and form-command helpers (ZAR-012).

Source of truth: docs/зарплата/співробітники.md, «Форми» and «Права».
"""

import frappe
from frappe import _
from frappe.utils import formatdate, getdate, nowdate

DOCTYPE = "Employee"
HISTORY = "Employee History"
LIST_FIELDS = ["employee_number", "title", "organization", "department", "position", "state"]
SORT = "title asc"
HR_KINDS = ("hire", "transfer", "dismissal")
RECENT_ACCRUALS = 10


def employees_on_date(date, organization=None, department=None, employment_type=None) -> list[str]:
    """Employees whose latest personnel record on the date has is_working = 1.

    Department and employment type are those of that latest record (a dismissal record has none of them, so a
    dismissed employee never matches). Used as the filter in all documents.
    """
    date = getdate(date)
    filters = {"period": ["<=", date]}
    if organization:
        filters["employee"] = [
            "in",
            frappe.get_all(DOCTYPE, filters={"organization": organization}, pluck="name", ignore_permissions=True) or [""],
        ]
    rows = frappe.get_all(
        HISTORY,
        filters=filters,
        fields=["employee", "is_working", "department", "employment_type"],
        order_by="period asc, creation asc",
        ignore_permissions=True,
    )
    last = {}
    for row in rows:
        last[row["employee"]] = row
    result = []
    for employee, row in last.items():
        if not row["is_working"]:
            continue
        if department and row["department"] != department:
            continue
        if employment_type and row["employment_type"] != employment_type:
            continue
        result.append(employee)
    return sorted(result)


def pick_query(doctype, txt, searchfield, start, page_len, filters):
    """Pick form: employees working on the document date; ``date`` (and optional filters) come in ``filters``."""
    filters = dict(filters or {})
    date = filters.pop("date", None)
    names = None
    if date:
        names = employees_on_date(
            date,
            organization=filters.pop("organization", None),
            department=filters.pop("department", None),
            employment_type=filters.pop("employment_type", None),
        )
        if not names:
            return []
    like = f"%{txt or ''}%"
    conditions = ["(`title` like %(like)s or `employee_number` like %(like)s)"]
    values = {"like": like, "start": int(start or 0), "page_len": int(page_len or 20)}
    if names is not None:
        conditions.append("`name` in %(names)s")
        values["names"] = names
    for key, value in filters.items():
        if key in ("organization", "department", "employment_type", "state"):
            conditions.append(f"`{key}` = %({key})s")
            values[key] = value
    return frappe.db.sql(
        f"""select `name`, `title`, `employee_number`, `department`, `position` from `tabEmployee`
        where {" and ".join(conditions)} order by `title` asc limit %(start)s, %(page_len)s""",
        values,
    )


@frappe.whitelist()
def get_list_settings():
    return {"fields": LIST_FIELDS, "order_by": SORT}


@frappe.whitelist()
def make_hr_document(employee, kind):
    """Draft Hire Transfer Dismissal for the employee (not saved); same contract as ZAR-027."""
    if kind not in HR_KINDS:
        frappe.throw(_("Невірний вид операції"))
    frappe.has_permission(DOCTYPE, "read", employee, throw=True)
    card = frappe.db.get_value(DOCTYPE, employee, ["organization", "state", "title"], as_dict=True)
    if not card:
        frappe.throw(_("Співробітника „{0}“ не знайдено").format(employee))
    working = card.state == "working"
    if kind == "hire" and working:
        frappe.throw(_("Співробітник „{0}“ вже працює").format(card.title))
    if kind != "hire" and not working:
        frappe.throw(
            _("Співробітник „{0}“ не працює на {1}").format(card.title, formatdate(nowdate(), "dd.mm.yyyy"))
        )
    return frappe.get_doc(
        {
            "doctype": "Hire Transfer Dismissal",
            "operation_kind": kind,
            "organization": card.organization,
            "employees": [{"employee": employee, "effective_date": nowdate()}],
        }
    ).as_dict()


@frappe.whitelist()
def recent_accruals(employee):
    """Last rows of the payroll register of the employee (tab «Нарахування»)."""
    frappe.has_permission(DOCTYPE, "read", employee, throw=True)
    return frappe.get_list(
        "Payroll Register",
        filters={"employee": employee},
        fields=["posting_date", "pay_period", "record_kind", "earning_kind", "amount"],
        order_by="posting_date desc, creation desc",
        limit_page_length=RECENT_ACCRUALS,
    )
