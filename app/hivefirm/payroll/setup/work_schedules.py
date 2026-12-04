# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined Work Schedule «П'ятиденка 8 годин» (ZAR-019).

Source of truth: docs/зарплата/графіки-роботи.md, «Структура».
The catalog has no `predefined_id` field and `code` is 9 characters, so the identifier `schedule_five_day_8`
is kept as a site default pointing to the schedule: the schedule stays recognisable after it is renamed.
"""

import frappe

DOCTYPE = "Work Schedule"
PREDEFINED_ID = "schedule_five_day_8"
PREDEFINED_TITLE = "П'ятиденка 8 годин"


def predefined_schedule():
    """Name of the predefined schedule, or None when it was not created yet."""
    name = frappe.db.get_default(PREDEFINED_ID)
    if name and frappe.db.exists(DOCTYPE, name):
        return name
    return None


def is_predefined(name):
    return bool(name) and name == predefined_schedule()


def ensure_predefined_schedule():
    """Create the predefined schedule when it is missing; an existing one is never overwritten."""
    if predefined_schedule():
        return
    # a schedule with the predefined title (created by hand) becomes the predefined element
    name = frappe.db.get_value(DOCTYPE, {"title": PREDEFINED_TITLE}, "name")
    if not name:
        doc = frappe.get_doc({"doctype": DOCTYPE, "title": PREDEFINED_TITLE, "schedule_type": "five_day"})
        doc.insert(ignore_permissions=True)  # weekdays: Mon-Fri 8 h 09:00-18:00 are filled by the controller
        name = doc.name
    frappe.db.set_default(PREDEFINED_ID, name)


def default_work_schedule():
    """Schedule for new employees and resources: the predefined one."""
    ensure_predefined_schedule()
    return predefined_schedule()


after_install = after_migrate = ensure_predefined_schedule
