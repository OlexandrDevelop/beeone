# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order, kind «Замовлення-наряд»: checks of the «Виконавці» table (PRD-030).

Source of truth: docs/продажі/замовлення-покупця.md («Поведінка колонок ТЧ „Виконавці“», «Додаткові перевірки
замовлення-наряду»). On save: the performer works in the organization, the interval of a row is valid and inside the
work interval, `hours` is counted by the server. On posting: errors (the performer, overlapping rows) and warnings that
never block (busy performer, busy resource, long works). «Роботи і послуги» or «Матеріали» filled and the edit rights of
the group «В роботі» are checked by `customer_order_post_checks.py` and `customer_order_status.py` (PRD-027, PRD-033);
the lock of the interval in «Завершене»/«Скасоване» is the lock of the whole document there.
"""

import frappe
from frappe.utils import get_datetime

from beeone_app.sales.doctype.customer_order import pricing
from beeone_app.sales.doctype.customer_order.customer_order_performers_form import recalc_hours
from beeone_app.sales.doctype.customer_order.customer_order_post_checks import _canceled
from beeone_app.sales.doctype.customer_order.customer_order_registry import post_check, save_check

TABLE = "performers"
REGISTER = "Resource Load Register"
UNAVAILABLE = "unavailable"


def _is_work_order(doc) -> bool:
    return doc.get("operation_kind") == "work_order"


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _title(employee) -> str:
    return frappe.db.get_value("Employee", employee, "title") or employee


def _interval(row):
    start, end = row.get("line_start"), row.get("line_end")
    return (get_datetime(start), get_datetime(end)) if start and end else (None, None)


# ---------------------------------------------------------------- load register (a function of the subsystem «роботи-і-послуги»)


def _busy_rows(doc, start, end, **filters):
    """Rows of the register of other documents that cross `[start, end)`."""
    registrar = doc.get("name")
    conditions = {"start": ["<", end], "end": [">", start], **filters}
    if registrar:
        conditions["registrar"] = ["!=", registrar]
    return frappe.get_all(REGISTER, filters=conditions, fields=["slots", "load_kind"])


def is_performer_busy(doc, employee, start, end) -> bool:
    """Is the employee busy at the interval in other documents."""
    return bool(_busy_rows(doc, start, end, employee=employee))


def is_resource_busy(doc, resource, start, end) -> bool:
    """Is the load of the resource above its capacity at the interval, the rows of this document not counted."""
    capacity = frappe.db.get_value("Enterprise Resource", resource, "capacity") or 1
    taken = sum(int(row.slots or 0) for row in _busy_rows(doc, start, end, enterprise_resource=resource))
    return taken + 1 > capacity


def warn_busy_performer(doc, row):
    employee = row.get("employee")
    start, end = _interval(row)
    if employee and start and end and is_performer_busy(doc, employee, start, end):
        frappe.msgprint(f"Виконавець {_title(employee)} зайнятий в інший час", indicator="orange")


# ---------------------------------------------------------------- on save


def _check_employee(doc, row, no):
    employee = row.get("employee")
    if not employee:
        return
    organization, state, title = frappe.db.get_value("Employee", employee, ["organization", "state", "title"]) or (None,) * 3
    if organization != doc.get("organization") or state == "dismissed":
        frappe.throw(f"Співробітник „{title or employee}“ (рядок {no}) не працює в організації")


def _check_interval(doc, row, no):
    start, end = _interval(row)
    if not start or not end:
        return
    if end <= start:
        frappe.throw(f"Закінчення раніше за початок у рядку {no}")
    if doc.get("work_start") and doc.get("work_end"):
        if start < get_datetime(doc.work_start) or end > get_datetime(doc.work_end):
            frappe.throw("Інтервал виконавця виходить за межі робіт")


@save_check
def check_performers_rows(doc):
    if not _is_work_order(doc):
        return
    for no, row in enumerate(_rows(doc), start=1):
        _check_employee(doc, row, no)
        _check_interval(doc, row, no)
        recalc_hours(row)


# ---------------------------------------------------------------- on posting


def _check_required_and_overlaps(doc):
    rows = _rows(doc)
    for no, row in enumerate(rows, start=1):
        if not row.get("employee"):
            frappe.throw(f"Не заповнено колонку „Співробітник“ у рядку {no} списку „Виконавці“")
    for first in range(len(rows)):
        for second in range(first + 1, len(rows)):
            if rows[first].employee != rows[second].employee:
                continue
            (a_start, a_end), (b_start, b_end) = _interval(rows[first]), _interval(rows[second])
            if a_start and b_start and a_start < b_end and b_start < a_end:
                frappe.throw(
                    f"Інтервали виконавця „{_title(rows[first].employee)}“ у рядках {first + 1} та {second + 1} перекриваються"
                )


def _warn_busy(doc):
    for row in _rows(doc):
        start, end = _interval(row)
        if not start or not end:
            continue
        warn_busy_performer(doc, row)
        resource = row.get("enterprise_resource")
        if resource and is_resource_busy(doc, resource, start, end):
            title = frappe.db.get_value("Enterprise Resource", resource, "title") or resource
            frappe.msgprint(f"Ресурс „{title}“ зайнятий на цей час", indicator="orange")


def _warn_duration(doc):
    if not (doc.get("work_start") and doc.get("work_end")):
        return
    interval = (get_datetime(doc.work_end) - get_datetime(doc.work_start)).total_seconds() / 3600
    total = sum((pricing._dec(row.get("duration_hours")) for row in doc.get("works") or []), pricing.Decimal(0))
    if total > pricing.Decimal(str(interval)):
        frappe.msgprint("Тривалість робіт перевищує інтервал виконання", indicator="orange")


@post_check
def check_performers_post(doc):
    if not _is_work_order(doc) or _canceled(doc):
        return
    _check_required_and_overlaps(doc)
    _warn_busy(doc)
    _warn_duration(doc)
