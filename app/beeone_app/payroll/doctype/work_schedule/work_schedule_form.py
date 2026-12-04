# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Form handlers of Work Schedule header (ZAR-016).

Source of truth: docs/зарплата/графіки-роботи.md, «Поведінка полів › Шапка».
"""

from beeone_app.core.forms import confirm, on_change, on_copy, on_create
from beeone_app.payroll.formdoc import set_value

DOCTYPE = "Work Schedule"
DEFAULT_TYPE = "five_day"
WORK_START = "09:00:00"
WORK_END = "18:00:00"

# hours by weekday (1 = Monday ... 7 = Sunday); the working days get 09:00-18:00
TYPICAL_HOURS = {
    "five_day": {1: 8, 2: 8, 3: 8, 4: 8, 5: 8, 6: 0, 7: 0},
    "six_day": {1: 7, 2: 7, 3: 7, 4: 7, 5: 7, 6: 5, 7: 0},
}


def typical_weekdays(schedule_type):
    """Rows of `weekdays` for the five-day and six-day types, empty for the others."""
    hours = TYPICAL_HOURS.get(schedule_type)
    if not hours:
        return []
    return [
        {
            "weekday": day,
            "hours": value,
            "start_time": WORK_START if value else None,
            "end_time": WORK_END if value else None,
        }
        for day, value in hours.items()
    ]


def visible_fields(doc):
    """Fields shown by the schedule type: `weekdays` for the five-day and six-day types only."""
    visible = {"exceptions"}
    if doc.get("schedule_type") in TYPICAL_HOURS:
        visible.add("weekdays")
    if doc.get("schedule_type") == "custom":
        visible.add("custom_month_hours")
    return visible


def fill_work_times(row):
    """A working row without a time interval gets 09:00-18:00; the hours are never recalculated from it."""
    if (row.get("hours") or 0) > 0 and not row.get("start_time") and not row.get("end_time"):
        row.start_time = WORK_START
        row.end_time = WORK_END


@on_change(DOCTYPE, "weekdays.hours")
def on_weekday_hours_change(doc, row=None):
    # the "Норма за місяць" panel is recalculated from the saved rows (ZAR-018)
    if row is not None:
        fill_work_times(row)


@on_change(DOCTYPE, "exceptions.exception_date")
def on_exception_date_change(doc, row=None):
    if row is not None and row.get("hours") is None:
        row.hours = 0


@on_create(DOCTYPE)
def fill_new_schedule(doc):
    doc.code = ""
    doc.schedule_type = DEFAULT_TYPE
    doc.custom_month_hours = 0
    doc.comment = ""
    doc.deletion_mark = 0
    set_value(doc, "weekdays", typical_weekdays(DEFAULT_TYPE))


@on_copy(DOCTYPE)
def fill_copy(doc, source):
    doc.code = ""
    doc.deletion_mark = 0
    doc.title = f"{source.get('title') or ''} (копія)"


@on_change(DOCTYPE, "schedule_type")
def on_schedule_type_change(doc, row=None):
    schedule_type = doc.get("schedule_type")
    if schedule_type in TYPICAL_HOURS:
        confirm("Перезаповнити дні тижня?", key="refill_weekdays")
    elif doc.get("weekdays"):
        confirm("Дні тижня буде очищено. Продовжити?", key="clear_weekdays")
    set_value(doc, "weekdays", typical_weekdays(schedule_type))
    if schedule_type != "custom":
        doc.custom_month_hours = 0
