# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Test data factories for the payroll subsystem."""

import frappe

from hivefirm.tests.factories import make_tag


def make_position(**values):
    """Create and save a Position with a unique default title."""
    data = {
        "doctype": "Position",
        "title": f"Менеджер з продажу{make_tag()}",
    }
    data.update(values)
    position = frappe.get_doc(data)
    position.insert(ignore_permissions=True)
    return position


def make_work_schedule(**values):
    """Create and save a Work Schedule with a standard 5-day week."""
    data = {
        "doctype": "Work Schedule",
        "title": f"Графік {make_tag()}",
        "schedule_type": "five_day",
        "weekdays": [
            {"weekday": 1, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
            {"weekday": 2, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
            {"weekday": 3, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
            {"weekday": 4, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
            {"weekday": 5, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
            {"weekday": 6, "hours": 0.0},
            {"weekday": 7, "hours": 0.0},
        ],
    }
    data.update(values)
    schedule = frappe.get_doc(data)
    schedule.insert(ignore_permissions=True)
    return schedule
