# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Timesheet document (ZAR-037): structure, numbering and rights only.

Header behaviour is ZAR-038, rows ZAR-039 (checks in timesheet_form.validate_days), fill by the schedule ZAR-040, accounting of time ZAR-041, checks on posting ZAR-042.
The document has no movements.
"""

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ТБ"
REGISTER = "Worked Time Register"
MESSAGE_OUTSIDE_EMPLOYMENT = "Облік часу за {0} поза трудовими відносинами співробітника „{1}“"
MESSAGE_OVER_CAP = "Годин за {0} понад 24 для співробітника „{1}“"
HEADER_REQUIRED = (("organization", "Організація"), ("department", "Підрозділ"), ("period_month", "Місяць"))
MESSAGE_REQUIRED = "Не заповнено поле „{0}“"
MESSAGE_NO_ROWS = "Не заповнено список „Дні“"
MESSAGE_DUPLICATE = "Табель за {0} для підрозділу „{1}“ уже проведено ({2})"
MESSAGE_BEFORE_START = "Місяць табеля раніше початку обліку"
MESSAGE_PERIOD_CLOSED = "Дата документа в закритому періоді"

# ZAR-042: extension point of the accrual (ZAR-0xx): `check(doc)` throws when the timesheet must not be cancelled or edited in place
TIMESHEET_CANCEL_CHECKS = []


def register_cancel_check(check):
    """Connect a check of cancelling / editing the posted timesheet; it is called with the document."""
    if check not in TIMESHEET_CANCEL_CHECKS:
        TIMESHEET_CANCEL_CHECKS.append(check)
    return check


def check_no_posted_accrual(doc):
    """ZAR-076: a posted accrual of the same month and department blocks cancelling, reposting and editing in place.

    An accrual without a department covers the department when it lists an employee of the timesheet.
    """
    from .timesheet_form import month_start

    # документ з 1С (перенесення й обмін): 1С — головна для своїх документів, табель після нарахування в ній дозволений
    if frappe.flags.get("in_migration_utp") or not doc.get("period_month"):
        return
    month = month_start(doc.period_month)
    filters = {"docstatus": 1, "pay_period": month}
    if doc.get("organization"):
        filters["organization"] = doc.organization
    blocked = bool(frappe.get_all("Payroll Accrual", filters={**filters, "department": doc.get("department")}, limit=1))
    if not blocked:
        employees = list({r.employee for r in doc.get("days") or [] if r.get("employee")})
        if employees:
            names = frappe.get_all("Payroll Accrual", filters={**filters, "department": ["is", "not set"]}, pluck="name")
            blocked = bool(
                names
                and frappe.db.exists(
                    "Payroll Accrual Item",
                    {"parent": ["in", names], "parenttype": "Payroll Accrual", "parentfield": "accruals", "employee": ["in", employees]},
                )
            )
    if blocked:
        frappe.throw(
            _("Нарахування за {0} уже проведено; скасуйте його").format(month.strftime("%m.%Y")),
            frappe.ValidationError,
        )


register_cancel_check(check_no_posted_accrual)


class Timesheet(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        from .timesheet_form import calc_total, check_period_month, month_start, validate_days

        for fieldname, label in HEADER_REQUIRED:
            if not self.get(fieldname):
                frappe.throw(_(MESSAGE_REQUIRED).format(_(label)), frappe.MandatoryError)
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

    def before_submit(self):
        self.check_period_open()
        if not self.get("days"):
            frappe.throw(_(MESSAGE_NO_ROWS), frappe.ValidationError)
        self.check_unique()
        self.check_start_of_accounting()
        self.check_employment()

    def before_cancel(self):
        self.check_period_open()
        self.run_cancel_checks()

    def before_update_after_submit(self):
        """Editing in place (П17): the base class reposts (no movements); the rows and the period are checked again,
        and the accrual of the month blocks the edit through the extension point."""
        self.check_period_open()
        old = self.get_doc_before_save()
        if old is not None and old.get("posting_date") != self.get("posting_date"):
            self.check_period_open(old)
        if not self.get("days"):
            frappe.throw(_(MESSAGE_NO_ROWS), frappe.ValidationError)
        self.check_unique()
        self.check_start_of_accounting()
        self.check_employment()
        self.run_cancel_checks()

    def repost(self):
        self.check_period_open()
        self.run_cancel_checks()
        super().repost()

    def check_period_open(self, doc=None):
        from frappe.beeone.registers import posting

        if posting.period_locked(doc or self):
            frappe.throw(_(MESSAGE_PERIOD_CLOSED), frappe.ValidationError)

    def run_cancel_checks(self):
        for check in list(TIMESHEET_CANCEL_CHECKS):
            check(self)

    def check_unique(self):
        """One posted timesheet per (organization, department, month)."""
        from .timesheet_form import month_start

        month = month_start(self.period_month)
        other = frappe.db.get_value(
            "Timesheet",
            {
                "docstatus": 1,
                "organization": self.organization,
                "department": self.department,
                "period_month": month,
                "name": ["!=", self.name],
            },
            "name",
        )
        if other and not frappe.flags.get("in_migration_utp"):
            # the 1С history may have two timesheets of a month (e.g. one for a dismissed employee)
            title = frappe.db.get_value("Business Unit", self.department, "title") or self.department
            frappe.throw(
                _(MESSAGE_DUPLICATE).format(month.strftime("%m.%Y"), title, other), frappe.ValidationError
            )

    def check_start_of_accounting(self):
        from beeone_app.company.settings import get_setting

        from .timesheet_form import month_start

        start = get_setting("accounting_start_date")
        if start and month_start(self.period_month) < month_start(start):
            frappe.throw(_(MESSAGE_BEFORE_START), frappe.ValidationError)

    def check_employment(self):
        """The employees work in the department on the date of each row (Employee History)."""
        from frappe.utils import formatdate

        from .timesheet_form import MESSAGE_OUTSIDE_EMPLOYMENT as MESSAGE_ROW_OUTSIDE
        from .timesheet_form import _employee_title, employment_state

        if frappe.flags.get("in_migration_utp"):
            return  # the 1С history: the day of the dismissal is the last working day in 1С (КЗпП), not in Employee History
        for row in self.get("days") or []:
            if row.employee and row.work_date and not employment_state(self, row.employee, row.work_date):
                frappe.throw(
                    _(MESSAGE_ROW_OUTSIDE).format(
                        formatdate(getdate(row.work_date), "dd.mm.yyyy"), _employee_title(row.employee)
                    ),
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
        row.overtime_hours = flt(max(hours - norm - flt(row.get("holiday_hours")), 0), 2)
        row.holiday_overtime_hours = min(flt(row.get("holiday_hours")), max(hours - norm, 0))
    _reindex(doc)
    for message in messages:
        frappe.msgprint(message, indicator="orange")
    return messages
