# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Work time norm of a month by a Work Schedule (ZAR-018, algorithm A1).

Source of truth: docs/зарплата/графіки-роботи.md, «Алгоритм» А1.
"""

import calendar
import json
import math
from datetime import date
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import getdate

WEEK_TYPES = ("five_day", "six_day")
CUSTOM_DAY_HOURS = 8
CACHE_KEY = "hivefirm_work_norm"


def _hours(value) -> Decimal:
    return Decimal(str(value or 0))


def _cache():
    return frappe.cache() if callable(frappe.cache) else frappe.cache


def clear_cache(schedule: str | None = None) -> None:
    """Drop the cached norms of the schedule (all schedules when none is named)."""
    cache = _cache()
    if schedule:
        cache.hdel(CACHE_KEY, schedule)
    else:
        cache.delete_value(CACHE_KEY)


def _load(schedule: str) -> dict:
    """The data A1 needs, read once per schedule and kept until the schedule changes."""
    cache = _cache()
    data = cache.hget(CACHE_KEY, schedule)
    if data is None:
        doc = frappe.get_doc("Work Schedule", schedule)
        data = {
            "type": doc.schedule_type,
            "custom": str(_hours(doc.custom_month_hours)),
            "weekdays": {int(r.weekday): str(_hours(r.hours)) for r in doc.weekdays or []},
            "exceptions": {str(getdate(r.exception_date)): str(_hours(r.hours)) for r in doc.exceptions or []},
        }
        cache.hset(CACHE_KEY, schedule, data)
    return data


def _day_hours(data: dict, day: date) -> Decimal:
    exception = data["exceptions"].get(str(day))
    if exception is not None:
        return Decimal(exception)
    if data["type"] in WEEK_TYPES:
        return Decimal(data["weekdays"].get(day.isoweekday(), "0"))
    return Decimal(0)


def day_hours(schedule: str, date) -> Decimal:
    """Hours of one day: the exception of that date, else the weekday row (week types only)."""
    data = _load(schedule)
    if data["type"] == "custom":
        return Decimal(0)
    return _day_hours(data, getdate(date))


def month_norm(schedule: str, year: int, month: int) -> dict:
    """{"hours": Decimal, "days": int} of the month by algorithm A1."""
    data = _load(schedule)
    if data["type"] == "custom":
        hours = Decimal(data["custom"])
        return {"hours": hours, "days": math.ceil(hours / CUSTOM_DAY_HOURS)}
    hours = Decimal(0)
    days = 0
    for number in range(1, calendar.monthrange(year, month)[1] + 1):
        value = _day_hours(data, date(year, month, number))
        hours += value
        if value > 0:
            days += 1
    return {"hours": hours, "days": days}


@frappe.whitelist()
def get_month_norm(schedule: str, month: str) -> dict:
    """Norm of the month «YYYY-MM» for the «Норма за місяць» panel of the schedule form."""
    frappe.has_permission("Work Schedule", "read", schedule, throw=True)
    try:
        year, number = (int(part) for part in str(month).split("-")[:2])
        if not 1 <= number <= 12:
            raise ValueError
    except ValueError:
        frappe.throw(_("Місяць має бути у форматі РРРР-ММ"))
    norm = month_norm(schedule, year, number)
    return {"hours": float(norm["hours"]), "days": norm["days"]}
