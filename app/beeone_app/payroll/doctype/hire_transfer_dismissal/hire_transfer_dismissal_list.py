# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Hire Transfer Dismissal list: employee summary, filter by employee, submit right (ZAR-029).

Source of truth: docs/зарплата/кадрове-переміщення.md, «Форми» and «Права».
"""

import frappe

DOCTYPE = "Hire Transfer Dismissal"
ROW_DOCTYPE = "Hire Transfer Dismissal Employee"
POST_RIGHT = "Проведення кадрових документів"
LIST_FIELDS = ["name", "posting_date", "operation_kind", "organization", "docstatus"]
SORT = "posting_date desc, posting_time desc, creation desc"
SUMMARY_LIMIT = 3
ELLIPSIS = "…"
POST_PERMISSIONS = ("submit", "cancel")


def employee_summary(titles: list[str]) -> str:
    """Names separated by commas: up to three, then «…» when there are more."""
    shown = ", ".join(titles[:SUMMARY_LIMIT])
    return f"{shown}, {ELLIPSIS}" if len(titles) > SUMMARY_LIMIT else shown


def summaries(names: list[str]) -> dict[str, str]:
    """Employee summary of each document, in the order of the rows."""
    if not names:
        return {}
    rows = frappe.get_all(
        ROW_DOCTYPE,
        filters={"parent": ["in", names], "parenttype": DOCTYPE},
        fields=["parent", "employee"],
        order_by="idx asc",
        ignore_permissions=True,
    )
    employees = {r["employee"] for r in rows if r["employee"]}
    titles = {}
    if employees:
        titles = {
            e["name"]: e["title"]
            for e in frappe.get_all(
                "Employee", filters={"name": ["in", list(employees)]}, fields=["name", "title"], ignore_permissions=True
            )
        }
    result = {name: [] for name in names}
    for row in rows:
        if row["employee"]:
            result[row["parent"]].append(titles.get(row["employee"]) or row["employee"])
    return {name: employee_summary(values) for name, values in result.items()}


@frappe.whitelist()
def get_list_settings():
    return {"fields": LIST_FIELDS, "order_by": SORT, "summary_limit": SUMMARY_LIMIT}


@frappe.whitelist()
def get_employee_summaries(names):
    """Summaries for the documents visible to the user (permission and RLS apply)."""
    names = frappe.parse_json(names) if isinstance(names, str) else names
    allowed = frappe.get_list(DOCTYPE, filters={"name": ["in", names or [""]]}, pluck="name")
    return summaries(allowed)


@frappe.whitelist()
def documents_with_employee(employee):
    """Documents that have the employee in the table (filter «Співробітник» of the list)."""
    if not employee:
        return []
    parents = frappe.get_all(
        ROW_DOCTYPE,
        filters={"employee": employee, "parenttype": DOCTYPE},
        pluck="parent",
        ignore_permissions=True,
        distinct=True,
    )
    return frappe.get_list(DOCTYPE, filters={"name": ["in", parents or [""]]}, pluck="name")


def has_post_right(user=None) -> bool:
    from beeone_app.payroll.doctype.employee.employee_form import has_right

    return has_right(POST_RIGHT, user)


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Posting and cancelling need the right «Проведення кадрових документів»; reading follows the roles."""
    if ptype in POST_PERMISSIONS and not has_post_right(user):
        return False
    return True
