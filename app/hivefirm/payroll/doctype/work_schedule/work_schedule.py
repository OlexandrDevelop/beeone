# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Work Schedule catalog (ZAR-015, ZAR-016)."""

import frappe
from frappe import _
from frappe.model.naming import getseries

from hivefirm.core.catalog import HiveFirmCatalog

MAX_MONTH_HOURS = 744
WEEK_TYPES = ("five_day", "six_day")


class WorkSchedule(HiveFirmCatalog):
    """Work Schedule directory entry."""

    def autoname(self):
        if not self.code:
            self.code = getseries("WS", 7)
        self.name = self.code

    def validate(self):
        super().validate()
        self._check_title()
        self._fill_default_weekdays()
        self._check_weekdays_match_type()
        self._check_custom_month_hours()
        self._check_deletion_mark()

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
            from hivefirm.payroll.doctype.work_schedule.work_schedule_form import typical_weekdays

            self.set("weekdays", typical_weekdays(self.schedule_type))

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
