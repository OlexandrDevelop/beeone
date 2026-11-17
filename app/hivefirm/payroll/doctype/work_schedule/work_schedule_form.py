# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Form handlers of Work Schedule header (ZAR-016).

Source of truth: docs/зарплата/графіки-роботи.md, «Поведінка полів › Шапка».
"""

from hivefirm.core.forms import confirm, on_change, on_copy, on_create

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


@on_create(DOCTYPE)
def fill_new_schedule(doc):
    doc.code = ""
    doc.schedule_type = DEFAULT_TYPE
    doc.custom_month_hours = 0
    doc.comment = ""
    doc.deletion_mark = 0
    doc.set("weekdays", typical_weekdays(DEFAULT_TYPE))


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
    doc.set("weekdays", typical_weekdays(schedule_type))
    if schedule_type != "custom":
        doc.custom_month_hours = 0
