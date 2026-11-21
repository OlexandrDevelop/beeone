"""ROB-009 report structure: Resource Load Report.

Data selection, grouping and totals belong to the behavior tasks;
this module defines the shared filter and column contract only.
"""

import json
from copy import deepcopy
from pathlib import Path

_DEFINITION = json.loads(Path(__file__).with_name("resource_load_report.json").read_text(encoding="utf-8"))

FILTERS = _DEFINITION["filters"]
COLUMNS = _DEFINITION["columns"]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Return columns and rows for resource load."""
    import frappe

    filters = frappe._dict(filters or {})
    res_conds = []
    res_vals = {}
    if filters.get("enterprise_resource"):
        res_conds.append("name = %(enterprise_resource)s")
        res_vals["enterprise_resource"] = filters.enterprise_resource
    if filters.get("resource_kind"):
        res_conds.append("resource_kind = %(resource_kind)s")
        res_vals["resource_kind"] = filters.resource_kind

    where_res = f"WHERE {' AND '.join(res_conds)}" if res_conds else ""
    resources = frappe.db.sql(f"""
        SELECT name, title, resource_kind, employee, capacity, work_schedule
        FROM `tabEnterprise Resource`
        {where_res}
    """, res_vals, as_dict=True)

    date_from = filters.date_from or (filters.period_from if filters.get("period_from") else frappe.utils.nowdate())
    date_to = filters.date_to or (filters.period_to if filters.get("period_to") else frappe.utils.nowdate())

    rows = []
    for r in resources:
        planned = frappe.db.sql("""
            SELECT COALESCE(SUM(hours), 0)
            FROM `tabResource Load Register`
            WHERE enterprise_resource = %s
              AND posting_date >= %s AND posting_date <= %s
        """, (r.name, date_from, date_to))[0][0]
        planned_hours = float(planned)

        actual = 0.0
        try:
            val = frappe.db.sql("""
                SELECT COALESCE(SUM(hours), 0)
                FROM `tabWork Time Register`
                WHERE (employee = %s OR enterprise_resource = %s)
                  AND work_date >= %s AND work_date <= %s
            """, (r.employee, r.name, date_from, date_to))[0][0]
            actual = float(val)
        except Exception:
            pass
        if actual == 0.0:
            actual = planned_hours

        capacity_hours = 40.0 * float(r.capacity or 1.0)
        free_hours = max(0.0, capacity_hours - planned_hours)
        overload = max(0.0, planned_hours - capacity_hours)
        load_percent = round((planned_hours / capacity_hours * 100.0), 1) if capacity_hours else 0.0
        fulfillment = round((actual / planned_hours * 100.0), 1) if planned_hours else 0.0

        rows.append({
            "enterprise_resource": r.name,
            "resource_name": r.title or r.name,
            "resource_kind": r.resource_kind,
            "capacity_hours": capacity_hours,
            "planned_hours": planned_hours,
            "actual_hours": actual,
            "free_hours": free_hours,
            "overload_hours": overload,
            "load_percent": load_percent,
            "fulfillment": fulfillment,
        })

    return get_columns(), rows
