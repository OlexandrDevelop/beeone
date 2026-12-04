# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order, kind «Замовлення-наряд»: behavior of the columns of the «Виконавці» table (PRD-030).

Source of truth: docs/продажі/замовлення-покупця.md («Поведінка колонок ТЧ „Виконавці“»). A new row takes the performer
and the interval of the header; `hours` is always counted by the server. The checks are in
`customer_order_performers_checks.py`.
"""

import frappe
from frappe.utils import get_datetime

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, totals
from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Customer Order"
TABLE = "performers"
SECONDS_PER_HOUR = 3600
# the groups of the state in which the interval of a row is read-only
LOCKED_GROUPS = ("completed", "canceled")


def _is_work_order(doc) -> bool:
    return pricing._get(doc, "operation_kind") == "work_order"


def _rows(doc):
    return list(pricing._get(doc, TABLE, []) or [])


def calc_hours(line_start, line_end) -> float:
    """(`line_end` − `line_start`) in hours rounded to 0.01; zero while the interval is incomplete or reversed."""
    if not line_start or not line_end:
        return 0.0
    seconds = (get_datetime(line_end) - get_datetime(line_start)).total_seconds()
    if seconds <= 0:
        return 0.0
    return float(pricing._round2(pricing.Decimal(str(seconds)) / SECONDS_PER_HOUR))


def recalc_hours(row):
    pricing._set(row, "hours", calc_hours(pricing._get(row, "line_start"), pricing._get(row, "line_end")))


def fill_new_rows(doc):
    """A row added empty takes the default performer and the interval of the header; a row without an interval gets it too."""
    work_start, work_end = pricing._get(doc, "work_start"), pricing._get(doc, "work_end")
    default = pricing._get(doc, "default_performer")
    for row in _rows(doc):
        fresh = not any(pricing._get(row, column) for column in ("employee", "enterprise_resource", "line_start", "line_end"))
        if fresh and default:
            pricing._set(row, "employee", default)
        if not pricing._get(row, "line_start") and work_start:
            pricing._set(row, "line_start", work_start)
        if not pricing._get(row, "line_end") and work_end:
            pricing._set(row, "line_end", work_end)


def locked_columns(doc) -> tuple:
    """Metadata of the table: the columns that are read-only now (`hours` always; the interval in «Завершене»/«Скасоване»)."""
    state = pricing._get(doc, "order_state")
    group = frappe.db.get_value("Customer Order State", state, "state_group") if state else None
    return ("hours", "line_start", "line_end") if group in LOCKED_GROUPS else ("hours",)


def resource_column_visible() -> bool:
    """`enterprise_resource` is shown only when the database has resources of the enterprise."""
    return bool(frappe.db.exists("Enterprise Resource", {"deletion_mark": 0}))


# ---------------------------------------------------------------- columns


@on_change(DOCTYPE, "performers.line_start")
def on_change_line_start(doc, row=None):
    if row is not None:
        recalc_hours(row)


@on_change(DOCTYPE, "performers.line_end")
def on_change_line_end(doc, row=None):
    if row is not None:
        recalc_hours(row)


@on_change(DOCTYPE, "performers.employee")
def on_change_performer_employee(doc, row=None):
    """`hours` is counted again; the performer busy at that time in other documents is only warned about."""
    if row is None:
        return
    recalc_hours(row)
    from beeone_app.sales.doctype.customer_order import customer_order_performers_checks as checks

    checks.warn_busy_performer(doc, row)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "performers.employee", message="Співробітник „{значення}“ (рядок {рядок}) не працює в організації")
def performer_employee_choice(doc, row=None):
    filters = {"state": ["!=", "dismissed"], "deletion_mark": 0}
    if pricing._get(doc, "organization"):
        filters["organization"] = pricing._get(doc, "organization")
    return filters


@choice(DOCTYPE, "performers.enterprise_resource")
def performer_resource_choice(doc, row=None):
    filters = {"deletion_mark": 0}
    if pricing._get(doc, "department"):
        filters["department"] = pricing._get(doc, "department")
    return filters


# ---------------------------------------------------------------- totals


@totals(DOCTYPE)
def calc_performers(doc):
    if not _is_work_order(doc):
        return
    fill_new_rows(doc)
    for row in _rows(doc):
        recalc_hours(row)
