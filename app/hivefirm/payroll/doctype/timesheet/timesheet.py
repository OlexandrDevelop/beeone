# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Timesheet document (ZAR-037): structure, numbering and rights only.

Header behaviour is ZAR-038, rows ZAR-039 (checks in timesheet_form.validate_days), fill by the schedule ZAR-040, accounting of time ZAR-041, checks on posting ZAR-042.
The document has no movements.
"""

import frappe
from frappe import _
from frappe.utils import getdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ТБ"
REGISTER = "Worked Time Register"
MESSAGE_OUTSIDE_EMPLOYMENT = "Облік часу за {0} поза трудовими відносинами співробітника „{1}“"
MESSAGE_OVER_CAP = "Годин за {0} понад 24 для співробітника „{1}“"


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

    @frappe.whitelist()
    def apply_worked_time(self):
        """Command «Врахувати облік часу» (ZAR-041): А2; the flag «Врахувати облік робочого часу» is a parameter of the form."""
        from .timesheet_form import calc_total

        messages = apply_worked_time(self)
        self.total_hours = calc_total(self)
        return {
            "days": [row.as_dict() for row in self.get("days")],
            "total_hours": self.total_hours,
            "messages": messages,
        }

    def make_movements(self) -> dict[str, list[dict]]:
        return {}


def worked_time_by_day(doc) -> dict:
    """Σ `hours` of the register (`hourly`) of the organization in the month: {(employee, date): hours}."""
    from frappe.utils import flt, get_last_day, getdate

    from .timesheet_form import month_start

    start = month_start(doc.period_month)
    filters = {
        "record_kind": "hourly",
        "employee": ["is", "set"],
        "posting_date": ["between", [start, get_last_day(start)]],
    }
    if doc.get("organization"):
        filters["organization"] = doc.organization
    sums: dict = {}
    for r in frappe.get_all(REGISTER, filters=filters, fields=["employee", "posting_date", "hours"], limit_page_length=0):
        key = (r.employee, getdate(r.posting_date))
        sums[key] = sums.get(key, 0) + flt(r.hours)
    return sums


def apply_worked_time(doc) -> list[str]:
    """А2: `hours` of a day = Σ hours of the register; over the schedule norm — `overtime_hours` = Σ − norm;
    `mark` = worked; days without records and employees without records are not changed. A day outside the
    employment is skipped, `hours` are capped at 24; both give a message. Returns the messages."""
    from frappe.utils import flt, formatdate

    from .timesheet_form import (
        MAX_HOURS,
        TABLE,
        WORKED,
        _employee_title,
        _is_civil_contract,
        _reindex,
        employment_state,
        schedule_hours,
    )

    messages = []
    rows = {(r.employee, getdate(r.work_date)): r for r in doc.get(TABLE) or [] if r.employee and r.work_date}
    for (employee, date), total in sorted(worked_time_by_day(doc).items(), key=lambda i: (i[0][0], i[0][1])):
        total = flt(total, 2)
        if total <= 0 or _is_civil_contract(employee, date):
            continue
        shown, title = formatdate(date, "dd.mm.yyyy"), _employee_title(employee)
        if not employment_state(doc, employee, date):
            messages.append(_(MESSAGE_OUTSIDE_EMPLOYMENT).format(shown, title))
            continue
        hours = total
        if hours > MAX_HOURS:
            hours = MAX_HOURS
            messages.append(_(MESSAGE_OVER_CAP).format(shown, title))
        norm = schedule_hours(doc, employee, date)
        row = rows.get((employee, date))
        if row is None:
            row = doc.append(TABLE, {"employee": employee, "work_date": date})
            rows[(employee, date)] = row
        row.mark = WORKED
        row.hours = hours
        row.overtime_hours = flt(max(hours - norm, 0), 2)
    _reindex(doc)
    for message in messages:
        frappe.msgprint(message, indicator="orange")
    return messages
