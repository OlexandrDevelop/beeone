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


REPORT = "Resource Load Report"
DETAIL = "enterprise_resource"
SUMS = ("capacity_hours", "planned_hours", "actual_hours", "free_hours", "overload_hours")


def get_report_structure(filters=None):
    """The tab «Структура»: the levels are the resource kind and the department; the resource (the default: the
    list of resources as before) is the row itself. Resources: the capacity over the planned and the actual hours,
    the free hours over the overload."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[("resource_kind", "Resource Kind"), ("department", "Department"), (DETAIL, "Resource")],
        default=[DETAIL],
        resources=[
            ("hours", "Capacity, h", ("capacity_hours", "Capacity, h"), ("planned_hours", "Planned, h"),
             ("actual_hours", "Actual, h")),
            ("balance", "Free, h", ("free_hours", "Free, h"), ("overload_hours", "Overload, h")),
        ],
    )


def execute(filters=None):
    """Scheduled capacity, planned bookings and independently recorded hourly work."""
    from datetime import datetime, time, timedelta
    import frappe
    from frappe.utils import getdate, get_datetime, flt, cint, nowdate
    from beeone_app.payroll.work_norm import day_hours

    filters = frappe._dict(filters or {})
    start = getdate(filters.date_from or filters.period_from or nowdate())
    end = getdate(filters.date_to or filters.period_to or nowdate())
    if start > end or (filters.granularity in ("Hour", "hour") and (end - start).days > 92):
        frappe.throw(frappe._("Invalid reporting period"))
    conditions = {"is_active": 1, "deletion_mark": 0}
    for key in ("resource_kind", "department"):
        if filters.get(key):
            conditions[key] = filters[key]
    if filters.enterprise_resource:
        conditions["name"] = filters.enterprise_resource
    resources = frappe.get_list("Enterprise Resource", filters=conditions,
        fields=["name", "title", "resource_kind", "employee", "capacity", "work_schedule", "department"],
        limit_page_length=0)
    interval_start, interval_end = datetime.combine(start, time.min), datetime.combine(end + timedelta(days=1), time.min)
    rows = []
    for resource in resources:
        planned, unavailable = 0.0, 0.0
        booking_filters = {"enterprise_resource": resource.name, "start": ["<", interval_end], "end": [">", interval_start]}
        if filters.organization:
            booking_filters["organization"] = filters.organization
        if filters.customer_order:
            booking_filters["customer_order"] = filters.customer_order
        for booking in frappe.get_list("Resource Load Register", filters=booking_filters,
            fields=["start", "end", "hours", "direction", "load_kind"], limit_page_length=0):
            a, b = get_datetime(booking.start), get_datetime(booking.end)
            fraction = (min(b, interval_end) - max(a, interval_start)).total_seconds() / (b - a).total_seconds() if b > a else 0
            amount = flt(booking.hours) * fraction * (-1 if booking.direction == "expense" else 1)
            if booking.load_kind == "unavailable":
                unavailable += amount
            else:
                planned += amount
        capacity = 0.0
        if resource.work_schedule:
            for day in range((end - start).days + 1):
                capacity += float(day_hours(resource.work_schedule, start + timedelta(days=day)))
        capacity = max(capacity * flt(resource.capacity or 1) - unavailable, 0)
        actual = 0.0
        if resource.employee and cint(filters.get("with_actual", 1)):
            actual_filters = {"employee": resource.employee, "record_kind": "hourly",
                              "posting_date": ["between", [start, end]]}
            if filters.organization:
                actual_filters["organization"] = filters.organization
            if filters.customer_order:
                actual_filters["order"] = filters.customer_order
            actual = sum(flt(r.hours) * (-1 if r.direction == "expense" else 1) for r in
                frappe.get_list("Worked Time Register", filters=actual_filters,
                                fields=["hours", "direction"], limit_page_length=0))
        rows.append(dict(enterprise_resource=resource.name, resource_name=resource.title,
            resource_kind=resource.resource_kind, capacity_hours=flt(capacity, 1), planned_hours=flt(planned, 1),
            actual_hours=flt(actual, 1), free_hours=flt(max(capacity - planned, 0), 1),
            overload_hours=flt(max(planned - capacity, 0), 1),
            load_percent=flt(planned / capacity * 100, 1) if capacity else 0,
            fulfillment=flt(actual / planned * 100, 1) if planned else 0, department=resource.department))
    from beeone_app.administration.report import report_structure

    columns, rows = report_structure.apply_list(
        REPORT, get_report_structure(filters), get_columns(), rows, SUMS, detail=DETAIL,
        precision={f: 1 for f in SUMS},
        label=report_structure.labeller(doctypes={"department": "Business Unit"}),
        value=lambda row, key: row.get("resource_name") or row.get(DETAIL) if key == DETAIL else row.get(key),
    )
    for row in rows:
        if row.get("is_group"):
            capacity, planned = flt(row["capacity_hours"]), flt(row["planned_hours"])
            row["load_percent"] = flt(planned / capacity * 100, 1) if capacity else 0
            row["fulfillment"] = flt(flt(row["actual_hours"]) / planned * 100, 1) if planned else 0
    return columns, rows
