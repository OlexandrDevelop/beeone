# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Timesheet document (ZAR-037): structure, numbering and rights only.

Header behaviour is ZAR-038, rows ZAR-039 (checks in timesheet_form.validate_days), fill by the schedule ZAR-040, accounting of time ZAR-041, checks on posting ZAR-042.
The document has no movements.
"""

import frappe
from frappe import _

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ТБ"


class Timesheet(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        from .timesheet_form import calc_total, check_period_month, month_start, validate_days

        if self.period_month:
            if self.is_new() or self.has_value_changed("period_month"):
                check_period_month(self.period_month)
            self.period_month = month_start(self.period_month)
        self.check_department()
        validate_days(self)
        # the total is counted by the system, never taken from the form
        self.total_hours = calc_total(self)

    def check_department(self):
        if not self.department:
            return
        unit_type = frappe.db.get_value("Business Unit", self.department, "unit_type")
        if unit_type != "department":
            frappe.throw(
                _("Структурна одиниця „{0}“ не є підрозділом").format(self.department),
                frappe.ValidationError,
            )

    @frappe.whitelist()
    def mark_range(self, employee, date_from, date_to, mark):
        """«Позначити діапазон» (ZAR-039)."""
        from .timesheet_form import mark_range

        return mark_range(self, employee, date_from, date_to, mark)

    @frappe.whitelist()
    def fill_by_schedule(self):
        """Command «Заповнити за графіком» (ZAR-040): the rows of А1; the form asks the confirmation itself."""
        from .timesheet_form import calc_total, fill_by_schedule

        fill_by_schedule(self)
        self.total_hours = calc_total(self)
        return {"days": [row.as_dict() for row in self.get("days")], "total_hours": self.total_hours}

    def make_movements(self) -> dict[str, list[dict]]:
        return {}
