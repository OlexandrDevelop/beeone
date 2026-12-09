# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Timesheet: behaviour of the header (ZAR-038) and of the columns of the table «Дні» (ZAR-039).

Source: docs/зарплата/табель.md (Поведінка полів › Шапка, ТЧ «Дні»; Алгоритми › А1; Форми › Позначити діапазон).
"""

import frappe
from frappe import _
from frappe.utils import add_days, add_months, flt, formatdate, get_first_day, get_last_day, getdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.payroll.formdoc import set_value, append_row

DOCTYPE = "Timesheet"
TABLE = "days"
WORKED = "worked"
DAY_OFF = "day_off"
LAST_DEFAULT_DAY = 10
SCHEDULE_HOURS_MARKS = (WORKED, "business_trip", "idle")
CIVIL_CONTRACT = "civil_contract"
MAX_HOURS = 24

CONFIRM_REFILL = "Перезаповнити таблицю „Дні“?"
CONFIRM_CLEAR = "Очистити таблицю „Дні“?"
MESSAGE_DEPARTMENT = "Структурна одиниця „{значення}“ не є підрозділом"
MESSAGE_ORGANIZATION = "Немає доступу до організації"
MESSAGE_RESPONSIBLE = "Співробітник „{значення}“ не працює в підрозділі табеля на дату документа"
MESSAGE_MONTH = "Місяць табеля не може бути пізнішим за наступний місяць"
MESSAGE_EMPLOYEE = "Співробітник „{значення}“ не працював у підрозділі табеля в місяці табеля"
MESSAGE_NOT_IN_DEPARTMENT = "Співробітник „{0}“ не працював у підрозділі „{1}“ у {2}"
MESSAGE_CIVIL_CONTRACT = "Співробітник „{0}“ за договором ЦПХ: табель не ведеться"
MESSAGE_OUTSIDE_MONTH = "Дата {0} поза місяцем табеля"
MESSAGE_OUTSIDE_EMPLOYMENT = "Дата {0} поза трудовими відносинами співробітника „{1}“ у підрозділі табеля"
MESSAGE_DUPLICATE_DATE = "Дата {0} повторюється для співробітника „{1}“"
MESSAGE_HOURS_RANGE = "Годин у рядку {0} поза діапазоном 0…24"
MESSAGE_HOURS_ZERO = "Для позначки „{0}“ години мають бути 0 (рядок {1})"
MESSAGE_OVERTIME = "Надурочні більші за відпрацьовані (рядок {0})"
MESSAGE_MARK_REQUIRED = "Не заповнено позначку (рядок {0})"


def month_start(value):
    return get_first_day(getdate(value))


def default_period_month(today=None):
    """The first day of the previous month up to and including the 10th, otherwise of the current one."""
    today = getdate(today or frappe.utils.nowdate())
    first = get_first_day(today)
    return add_months(first, -1) if today.day <= LAST_DEFAULT_DAY else first


def latest_period_month(today=None):
    """The first day of the month after the current one."""
    return add_months(get_first_day(getdate(today or frappe.utils.nowdate())), 1)


def check_period_month(value, today=None):
    if month_start(value) > latest_period_month(today):
        frappe.throw(MESSAGE_MONTH, frappe.ValidationError)


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _setting(name):
    from beeone_app.company.settings import DOCTYPE as SETTINGS, get_setting

    if not frappe.get_meta(SETTINGS).has_field(name):
        return None
    return get_setting(name)


def _user_organization():
    return _user_default("organization") or _setting("default_organization")


def _user_department():
    return _user_default("department") or _setting("default_department")


def _user_employee(organization):
    filters = {"user": frappe.session.user, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    return frappe.db.get_value("Employee", filters, "name")


def _is_new(doc):
    return bool(doc.is_new()) if hasattr(doc, "is_new") else not doc.get("creation")


def _row_value(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


# ---------------------------------------------------------------- algorithm А1 (days of the table by the schedule)


def fill_by_schedule(doc):
    """А1: for each employee working in the department (civil contracts excluded), a row per day of the month
    inside the employment; `hours` by the work schedule of that day, `mark` = worked for hours > 0, otherwise day
    off. The rows are sorted by the employee (full name), then by the date."""
    set_value(doc, TABLE, [])
    department, month = doc.get("department"), doc.get("period_month")
    if not department or not month:
        return
    employees = department_employees(doc, civil_contract=False)
    for employee in sorted(employees, key=lambda e: ((_employee_title(e) or "").casefold(), e)):
        append_employee_days(doc, employee)
    _reindex(doc)



def month_days(doc):
    start = month_start(doc.get("period_month"))
    end = get_last_day(start)
    day = start
    while day <= end:
        yield day
        day = add_days(day, 1)


def department_employees(doc, civil_contract=True):
    """Employees who worked in the department of the document on any day of its month."""
    from beeone_app.payroll.employee_history import employees_working_in_department

    if not doc.get("department") or not doc.get("period_month"):
        return set()
    employees = set()
    for day in month_days(doc):
        employees.update(employees_working_in_department(doc.department, day))
    if not civil_contract:
        employees = {e for e in employees if not _is_civil_contract(e)}
    return employees


def _is_civil_contract(employee, date=None):
    from beeone_app.payroll.employee_history import state_on

    state = state_on(employee, date) if date else None
    kind = state["employment_type"] if state else frappe.db.get_value("Employee", employee, "employment_type")
    return kind == CIVIL_CONTRACT


def employment_state(doc, employee, date):
    """The Employee History state on the date when the employee works in the department of the document."""
    from beeone_app.payroll.employee_history import state_on

    state = state_on(employee, date)
    if state and not state["is_working"] and frappe.utils.getdate(state["period"]) == frappe.utils.getdate(date):
        # the day of the dismissal is the last working day (КЗпП ст. 47): the state of the day before
        state = state_on(employee, frappe.utils.add_days(date, -1))
    if state and state["is_working"] and state["department"] == doc.get("department"):
        return state
    return None


def schedule_hours(doc, employee, date) -> float:
    from beeone_app.payroll.work_norm import day_hours

    state = employment_state(doc, employee, date)
    return flt(day_hours(state["work_schedule"], date)) if state and state["work_schedule"] else 0.0


def append_employee_days(doc, employee):
    """А1 for one employee: a row per day of the month inside the employment; the days of the posted vacations and sick
    leaves get their mark and no hours (T-2559)."""
    from beeone_app.payroll.absences import absence_marks

    start = month_start(doc.get("period_month"))
    absent = absence_marks(employee, start, get_last_day(start))
    for day in month_days(doc):
        if employment_state(doc, employee, day) and not _is_civil_contract(employee, day):
            hours = schedule_hours(doc, employee, day)
            mark = absent.get(day) or (WORKED if hours > 0 else DAY_OFF)
            append_row(doc,
                TABLE,
                {
                    "employee": employee,
                    "work_date": day,
                    "mark": mark,
                    # a business trip keeps the hours of the schedule (табель.md, А1)
                    "hours": hours if mark in (WORKED, "business_trip") else 0,
                    "overtime_hours": 0,
                },
            )


def refill(doc):
    """Refill after a confirmation; a refusal keeps the changed field and the rows as they were."""
    confirm(CONFIRM_REFILL, key="refill_days")
    fill_by_schedule(doc)


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_timesheet(doc):
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_organization()
    doc.department = _user_department()
    doc.period_month = default_period_month()
    doc.responsible = _user_employee(doc.organization)
    doc.owner = frappe.session.user
    doc.comment = None
    doc.total_hours = 0


@on_copy(DOCTYPE)
def on_copy_timesheet(doc, source):
    """The number is new (the platform numbering), the date is current, the author is not copied."""
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.owner = None
    doc.total_hours = calc_total(doc)


# ---------------------------------------------------------------- header changes


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The rows are cleared after a confirmation. A Business Unit has no organization, so the department cannot
    stop belonging to the new one and stays; the responsible of another organization is cleared."""
    if row is not None:
        return
    if doc.get(TABLE):
        confirm(CONFIRM_CLEAR, key="clear_days")
        set_value(doc, TABLE, [])
    responsible = doc.get("responsible")
    if responsible and frappe.db.get_value("Employee", responsible, "organization") != doc.get("organization"):
        doc.responsible = None
    doc.total_hours = calc_total(doc)


@on_change(DOCTYPE, "department")
def on_change_department(doc, row=None):
    if row is not None:
        return
    refill(doc)
    doc.total_hours = calc_total(doc)


@on_change(DOCTYPE, "period_month")
def on_change_period_month(doc, row=None):
    if not doc.get("period_month"):
        return
    check_period_month(doc.period_month)
    doc.period_month = month_start(doc.period_month)
    refill(doc)
    doc.total_hours = calc_total(doc)


def apply_mark(doc, row, mark=None):
    """The consequences of a mark (ZAR-039): `hours` by the schedule for worked, business trip and idle, else 0;
    overtime is dropped for everything except worked."""
    mark = mark or _row_value(row, "mark")
    if not mark:
        return
    if mark in SCHEDULE_HOURS_MARKS:
        hours = schedule_hours(doc, _row_value(row, "employee"), _row_value(row, "work_date"))
    else:
        hours = 0
    row.mark = mark
    row.hours = hours
    if mark != WORKED:
        row.overtime_hours = 0
        row.night_hours = row.holiday_hours = row.holiday_overtime_hours = 0


def _reindex(doc):
    for number, row in enumerate(doc.get(TABLE) or [], 1):
        row.idx = number


@on_change(DOCTYPE, "days.employee")
def on_change_employee(doc, row=None):
    """A new employee gets the days of the month inside the employment (А1); the row the pick was made in is
    replaced by them."""
    employee = _row_value(row, "employee") if row is not None else None
    if not employee:
        return
    others = [r for r in doc.get(TABLE) or [] if r is not row and _row_value(r, "employee") == employee]
    if others:
        return
    if not _row_value(row, "work_date"):
        set_value(doc, TABLE, [r for r in doc.get(TABLE) if r is not row])
    append_employee_days(doc, employee)
    _reindex(doc)
    doc.total_hours = calc_total(doc)


@on_change(DOCTYPE, "days.work_date")
def on_change_work_date(doc, row=None):
    """`hours` is counted again by the schedule of the new date."""
    if row is not None and _row_value(row, "employee"):
        apply_mark(doc, row)
    doc.total_hours = calc_total(doc)


@on_change(DOCTYPE, "days.hours")
def on_change_hours(doc, row=None):
    doc.total_hours = calc_total(doc)


@on_change(DOCTYPE, "days.mark")
def on_change_mark(doc, row=None):
    if row is not None and _row_value(row, "employee") and _row_value(row, "work_date"):
        apply_mark(doc, row)
    doc.total_hours = calc_total(doc)


# ---------------------------------------------------------------- «Позначити діапазон»


def mark_range(doc, employee, date_from, date_to, mark):
    """Set the mark on the days of the range of the employee, with the changes of the mark; only inside the month of
    the document and the employment. Returns the number of the days changed."""
    if mark not in {m for m, _label in _marks()}:
        frappe.throw(_("Невідома позначка „{0}“").format(mark), frappe.ValidationError)
    start, end = month_start(doc.period_month), get_last_day(month_start(doc.period_month))
    first, last = max(getdate(date_from), start), min(getdate(date_to), end)
    by_date = {getdate(r.work_date): r for r in doc.get(TABLE) or [] if r.employee == employee}
    changed = 0
    day = first
    while day <= last:
        if employment_state(doc, employee, day):
            row = by_date.get(day)
            if row is None:
                row = append_row(doc, TABLE, {"employee": employee, "work_date": day, "hours": 0, "overtime_hours": 0})
            apply_mark(doc, row, mark)
            changed += 1
        day = add_days(day, 1)
    _reindex(doc)
    doc.total_hours = calc_total(doc)
    return changed


def _marks():
    from beeone_app.payroll.enums import TIMESHEET_MARK

    return TIMESHEET_MARK


# ---------------------------------------------------------------- checks of the rows


def _employee_title(employee):
    return frappe.db.get_value("Employee", employee, "title") or employee


def _mark_title(mark):
    from beeone_app.payroll.enums import label

    return _(label("timesheet_mark", mark))


def validate_days(doc):
    """The checks of the columns of «Дні» on save, in the order of the row."""
    seen = set()
    month = month_start(doc.period_month) if doc.get("period_month") else None
    department_title = None
    for number, row in enumerate(doc.get(TABLE) or [], 1):
        employee, work_date, mark = row.employee, row.work_date, row.mark
        title = _employee_title(employee) if employee else ""
        if employee and month:
            if employee not in department_employees(doc):
                department_title = department_title or frappe.db.get_value(
                    "Business Unit", doc.department, "title"
                ) or doc.department
                frappe.throw(
                    _(MESSAGE_NOT_IN_DEPARTMENT).format(title, department_title, month.strftime("%m.%Y")),
                    frappe.ValidationError,
                )
            if _is_civil_contract(employee, work_date):
                frappe.throw(_(MESSAGE_CIVIL_CONTRACT).format(title), frappe.ValidationError)
        if work_date and month:
            date = getdate(work_date)
            shown = formatdate(date, "dd.mm.yyyy")
            if month_start(date) != month:
                frappe.throw(_(MESSAGE_OUTSIDE_MONTH).format(shown), frappe.ValidationError)
            if employee and not employment_state(doc, employee, date) and not frappe.flags.get("in_migration_utp"):
                frappe.throw(_(MESSAGE_OUTSIDE_EMPLOYMENT).format(shown, title), frappe.ValidationError)
            if (employee, date) in seen:
                frappe.throw(_(MESSAGE_DUPLICATE_DATE).format(shown, title), frappe.ValidationError)
            seen.add((employee, date))
        if not mark:
            frappe.throw(_(MESSAGE_MARK_REQUIRED).format(number), frappe.ValidationError)
        hours, overtime = flt(row.hours), flt(row.overtime_hours)
        if hours < 0 or hours > MAX_HOURS:
            frappe.throw(_(MESSAGE_HOURS_RANGE).format(number), frappe.ValidationError)
        if mark not in SCHEDULE_HOURS_MARKS and hours != 0:
            frappe.throw(_(MESSAGE_HOURS_ZERO).format(_mark_title(mark), number), frappe.ValidationError)
        if overtime < 0 or overtime > hours:
            frappe.throw(_(MESSAGE_OVERTIME).format(number), frappe.ValidationError)
        validate_special_hours(row, number)


# ---------------------------------------------------------------- totals


def calc_total(doc) -> float:
    """Σ `days.hours` of the rows with the mark «Працював»."""
    return flt(sum(flt(_row_value(r, "hours")) for r in doc.get(TABLE) or [] if _row_value(r, "mark") == WORKED), 2)


@totals(DOCTYPE)
def calc_totals(doc):
    doc.total_hours = calc_total(doc)


# ---------------------------------------------------------------- choices, access, visibility


@choice(DOCTYPE, "organization", message=MESSAGE_ORGANIZATION)
def organization_choice(doc, row=None):
    """The organizations of the access kind «Організації» (User Permission) of the session user."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import allowed_values

    allowed = allowed_values("Organization")
    return {} if allowed is None else {"name": ["in", allowed or [""]]}


@choice(DOCTYPE, "department", message=MESSAGE_DEPARTMENT)
def department_choice(doc, row=None):
    return {"unit_type": "department", "is_group": 0}


@choice(DOCTYPE, "responsible", message=MESSAGE_RESPONSIBLE)
def responsible_choice(doc, row=None):
    """The employees working in the department of the document on its date."""
    from beeone_app.payroll.employee_history import employees_working_in_department

    if not doc.get("department"):
        return {}
    date = doc.get("posting_date") or frappe.utils.nowdate()
    return {"name": ["in", employees_working_in_department(doc.department, date) or [""]]}


@choice(DOCTYPE, "days.employee", message=MESSAGE_EMPLOYEE)
def days_employee_choice(doc, row=None):
    """The employees of the organization who worked in the department in the month, not under a civil contract."""
    filters = {"name": ["in", sorted(department_employees(doc, civil_contract=False)) or [""]]}
    if doc.get("organization"):
        filters["organization"] = doc.organization
    return filters


def row_read_only_fields(row=None):
    """`idx` and `work_date`: the days are added and removed by the commands."""
    return ["idx", "work_date"]


def row_visible_fields(row):
    """`overtime_hours` only for the mark «Працював»."""
    fields = {"idx", "employee", "work_date", "mark", "hours"}
    if _row_value(row, "mark") == WORKED:
        fields.update({"overtime_hours", "night_hours", "holiday_hours", "holiday_overtime_hours"})
    return fields


def read_only_fields(doc):
    """`name`, `owner` and `total_hours` always; `department` and `period_month` after the first save; the date and
    time in a closed period."""
    fields = ["name", "owner", "total_hours"]
    if not _is_new(doc):
        fields += ["department", "period_month"]
    if doc.get("posting_date"):
        from frappe.beeone.registers import posting

        if posting.period_locked(doc):
            fields += ["posting_date", "posting_time"]
    return fields


def visible_fields(doc):
    """`organization` with `use_multiple_organizations`; the rest always."""
    from beeone_app.company.settings import is_enabled

    hidden = set() if is_enabled("use_multiple_organizations") else {"organization"}
    return {df.fieldname for df in frappe.get_meta(DOCTYPE).fields} - hidden


def validate_special_hours(row, number):
    """T-2586: night may overlap, holiday and overtime may not."""
    hours = flt(row.get("hours"))
    overtime, night, holiday, excess = (flt(row.get(f)) for f in
        ("overtime_hours", "night_hours", "holiday_hours", "holiday_overtime_hours"))
    if any(v < 0 or v > hours for v in (night, holiday, excess)) or excess > holiday or overtime + holiday > hours:
        frappe.throw(_("Invalid special hours (row {0})").format(number), frappe.ValidationError)
    if row.get("mark") != WORKED and any((overtime, night, holiday, excess)):
        frappe.throw(_("Special hours require the Worked mark (row {0})").format(number), frappe.ValidationError)
