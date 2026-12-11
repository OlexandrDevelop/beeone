# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Work Schedule catalog (ZAR-015, ZAR-016)."""

import json
from datetime import date, timedelta
from pathlib import Path

import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.utils import getdate, to_timedelta

from beeone_app.core.catalog import BeeOneCatalog

MAX_MONTH_HOURS = 744
WEEK_TYPES = ("five_day", "six_day")
# state holidays with a fixed date, art. 73 of the Labour Code: (month, day)
FIXED_HOLIDAYS = ((1, 1), (3, 8), (5, 1), (5, 8), (6, 28), (7, 15), (8, 24), (10, 1), (12, 25))


def _movable_holidays():
    """Easter and Trinity by year from the reference table the administrator updates every year."""
    path = Path(frappe.get_app_path("beeone_app", "payroll", "data", "movable_holidays.json"))
    return json.loads(path.read_text(encoding="utf-8"))


def _martial_law_periods():
    """Periods of the martial law [(from, to or None)] from the reference table the administrator updates (T-2829)."""
    path = Path(frappe.get_app_path("beeone_app", "payroll", "data", "martial_law.json"))
    rows = json.loads(path.read_text(encoding="utf-8")).get("periods") or []
    return [(getdate(row["from"]), getdate(row["to"]) if row.get("to") else None) for row in rows]


def martial_law_on(day):
    """True on a day of the martial law: ст. 73 КЗпП (holidays) and the shortened pre-holiday day do not apply
    (Закон № 2136-IX, ст. 6 ч. 6)."""
    day = getdate(day)
    return any(start <= day and (end is None or day <= end) for start, end in _martial_law_periods())


class WorkSchedule(BeeOneCatalog):
    """Work Schedule directory entry."""

    def autoname(self):
        if not self.code:
            self.code = getseries("WS", 7)
        self.name = self.code

    def validate(self):
        super().validate()
        self._check_title()
        self._fill_default_weekdays()
        self._check_weekday_rows()
        self._check_exception_rows()
        self._check_weekdays_match_type()
        self._check_custom_month_hours()
        self._check_full_time_schedule()
        self._check_deletion_mark()

    def on_update(self):
        from beeone_app.payroll.work_norm import clear_cache

        clear_cache(self.name)

    def on_trash(self):
        from beeone_app.payroll.setup.work_schedules import is_predefined
        from beeone_app.payroll.work_norm import clear_cache

        if is_predefined(self.name):
            frappe.throw(_("Предвизначений графік не можна видалити"))
        clear_cache(self.name)

    @frappe.whitelist()
    def fill_holidays(self, year):
        """«Заповнити святкові дні»: state holidays of the year (art. 73) and shortened pre-holiday days (art. 53); none on
        the days of the martial law (T-2829: the norm of hours is not lowered)."""
        year = int(year)
        taken = {getdate(row.exception_date) for row in self.exceptions or []}
        holidays = [date(year, month, day) for month, day in FIXED_HOLIDAYS]
        movable = _movable_holidays().get(str(year))
        message = None
        if movable:
            holidays += [getdate(value) for value in movable.values()]
        else:
            message = _("Немає рухомих свят на {0}").format(year)
        skipped = [day for day in holidays if martial_law_on(day)]
        if skipped:
            holidays = [day for day in holidays if day not in skipped]
            message = _("Воєнний стан: святкові й передсвяткові дні не встановлюються (Закон № 2136-IX, ст. 6)")
        added = []
        for day in sorted(holidays):
            if day not in taken:
                added.append((day, 0, _("Державне свято")))
        taken |= {day for day, _hours, _reason in added}
        for day in sorted(holidays):
            before = day - timedelta(days=1)
            if before.year != year or before in taken or martial_law_on(before):
                continue
            normal = self._normal_hours(before)
            if normal > 1:
                taken.add(before)
                added.append((before, normal - 1, _("Скорочений день перед святом")))
        for day, hours, reason in sorted(added):
            self.append("exceptions", {"exception_date": day, "hours": hours, "reason": reason})
        if message:
            frappe.msgprint(message)
        return {"added": len(added), "message": message}

    def _normal_hours(self, day):
        """Usual hours of the date by the weekday rows (week types only)."""
        if self.schedule_type not in WEEK_TYPES:
            return 0
        for row in self.weekdays or []:
            if row.weekday == day.isoweekday():
                return row.hours or 0
        return 0

    def _check_title(self):
        title = (self.title or "").strip()
        if not title:
            frappe.throw(_("Найменування обов'язкове"))
        self.title = title
        if frappe.db.exists("Work Schedule", {"title": title, "name": ["!=", self.name or ""]}):
            frappe.throw(_("Графік „{0}“ уже існує").format(title))

    def _fill_default_weekdays(self):
        """A schedule saved without the form handlers gets the typical week of its type."""
        if self.is_new() and not self.weekdays and self.schedule_type in WEEK_TYPES:
            from beeone_app.payroll.doctype.work_schedule.work_schedule_form import typical_weekdays

            self.set("weekdays", typical_weekdays(self.schedule_type))

    def _check_weekday_rows(self):
        from beeone_app.payroll.doctype.work_schedule.work_schedule_form import fill_work_times

        seen = set()
        for row in self.weekdays or []:
            n = row.idx
            if not row.name:
                fill_work_times(row)
            if not 1 <= (row.weekday or 0) <= 7:
                frappe.throw(_("День тижня у рядку {0} має бути від 1 до 7").format(n))
            if row.weekday in seen:
                frappe.throw(_("День тижня {0} повторюється").format(row.weekday))
            seen.add(row.weekday)
            hours = row.hours or 0
            if not 0 <= hours <= 24:
                frappe.throw(_("Годин у рядку {0} має бути від 0 до 24").format(n))
            if row.start_time and row.end_time:
                start = to_timedelta(row.start_time)
                end = to_timedelta(row.end_time)
                if end <= start:
                    frappe.throw(_("Закінчення раніше за початок у рядку {0}").format(n))
                if hours > (end - start).total_seconds() / 3600:
                    frappe.throw(_("Годин у рядку {0} має бути від 0 до 24").format(n))

    def _check_exception_rows(self):
        seen = set()
        for row in self.exceptions or []:
            if row.hours is None:
                row.hours = 0
            if not row.exception_date:
                frappe.throw(_("Дата у рядку {0} обов'язкова").format(row.idx))
            date = getdate(row.exception_date)
            if date in seen:
                frappe.throw(_("Дата {0} повторюється").format(date.strftime("%d.%m.%Y")))
            seen.add(date)
            if not 0 <= row.hours <= 24:
                frappe.throw(_("Годин у рядку {0} має бути від 0 до 24").format(row.idx))

    def _check_weekdays_match_type(self):
        rows = len(self.weekdays or [])
        expected = 7 if self.schedule_type in WEEK_TYPES else 0
        if rows != expected:
            frappe.throw(_("Склад днів тижня не відповідає типу графіка"))

    def _check_custom_month_hours(self):
        if self.schedule_type != "custom":
            return
        hours = self.custom_month_hours or 0
        if not 0 < hours <= MAX_MONTH_HOURS:
            frappe.throw(_("Норма місяця має бути від 0 до 744 годин"))

    def _check_full_time_schedule(self):
        """T-2597: the full-time schedule of a part-time one is another schedule, itself a full-time one."""
        full = self.get("full_time_schedule")
        if not full:
            return
        if full == self.name:
            frappe.throw(_("Графік повного робочого часу не може посилатися на себе"))
        if frappe.db.get_value("Work Schedule", full, "full_time_schedule"):
            frappe.throw(_("Графік повного робочого часу сам є графіком неповного часу"))

    def _check_deletion_mark(self):
        if not self.deletion_mark:
            return
        was_marked = not self.is_new() and frappe.db.get_value("Work Schedule", self.name, "deletion_mark")
        if was_marked:
            return
        if self._is_used_by_working_employee():
            frappe.throw(_("Графік „{0}“ використовується і не може бути позначений на видалення").format(self.title))

    def _is_used_by_working_employee(self):
        """True when the latest Employee History record of a working employee names this schedule."""
        if self.is_new() or not frappe.get_meta("Employee History").has_field("work_schedule"):
            return False
        for employee in set(
            frappe.get_all("Employee History", filters={"work_schedule": self.name}, pluck="employee", ignore_permissions=True)
        ):
            last = frappe.get_all(
                "Employee History",
                filters={"employee": employee},
                fields=["is_working", "work_schedule"],
                order_by="period desc, creation desc",
                limit=1,
                ignore_permissions=True,
            )
            if last and last[0].is_working and last[0].work_schedule == self.name:
                return True
        return False
