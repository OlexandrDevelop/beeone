# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Timesheet: behaviour of the header — date, organization, department, month, responsible, author, comment,
total hours (ZAR-038).

Source: docs/зарплата/табель.md (Поведінка полів › Шапка; Алгоритми › А1).
"""

import frappe
from frappe.utils import add_months, flt, get_first_day, get_last_day, getdate

from hivefirm.core.choice import choice
from hivefirm.core.forms import confirm, on_change, on_copy, on_create, totals

DOCTYPE = "Timesheet"
TABLE = "days"
WORKED = "worked"
DAY_OFF = "day_off"
LAST_DEFAULT_DAY = 10

CONFIRM_REFILL = "Перезаповнити таблицю „Дні“?"
CONFIRM_CLEAR = "Очистити таблицю „Дні“?"
MESSAGE_DEPARTMENT = "Структурна одиниця „{значення}“ не є підрозділом"
MESSAGE_ORGANIZATION = "Немає доступу до організації"
MESSAGE_RESPONSIBLE = "Співробітник „{значення}“ не працює в підрозділі табеля на дату документа"
MESSAGE_MONTH = "Місяць табеля не може бути пізнішим за наступний місяць"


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
    from hivefirm.company.settings import DOCTYPE as SETTINGS, get_setting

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


def fill_days(doc):
    """А1: for each employee working in the department, a row per day of the month inside the employment;
    `hours` by the work schedule of that day, `mark` = worked for hours > 0, otherwise day off."""
    from hivefirm.payroll.employee_history import employees_working_in_department, state_on
    from hivefirm.payroll.work_norm import day_hours

    doc.set(TABLE, [])
    department, month = doc.get("department"), doc.get("period_month")
    if not department or not month:
        return
    start = month_start(month)
    end = get_last_day(start)
    employees = set()
    day = start
    while day <= end:
        employees.update(employees_working_in_department(department, day))
        day = frappe.utils.add_days(day, 1)
    for employee in sorted(employees):
        day = start
        while day <= end:
            state = state_on(employee, day)
            if state and state["is_working"] and state["department"] == department:
                hours = flt(day_hours(state["work_schedule"], day)) if state["work_schedule"] else 0
                doc.append(
                    TABLE,
                    {
                        "employee": employee,
                        "work_date": day,
                        "mark": WORKED if hours > 0 else DAY_OFF,
                        "hours": hours,
                        "overtime_hours": 0,
                    },
                )
            day = frappe.utils.add_days(day, 1)


def refill(doc):
    """Refill after a confirmation; a refusal keeps the changed field and the rows as they were."""
    confirm(CONFIRM_REFILL, key="refill_days")
    fill_days(doc)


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
        doc.set(TABLE, [])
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


@on_change(DOCTYPE, "days.hours")
def on_change_hours(doc, row=None):
    doc.total_hours = calc_total(doc)


@on_change(DOCTYPE, "days.mark")
def on_change_mark(doc, row=None):
    doc.total_hours = calc_total(doc)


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
    from hivefirm.money.doctype.cash_payment.cash_payment_form import allowed_values

    allowed = allowed_values("Organization")
    return {} if allowed is None else {"name": ["in", allowed or [""]]}


@choice(DOCTYPE, "department", message=MESSAGE_DEPARTMENT)
def department_choice(doc, row=None):
    return {"unit_type": "department", "is_group": 0}


@choice(DOCTYPE, "responsible", message=MESSAGE_RESPONSIBLE)
def responsible_choice(doc, row=None):
    """The employees working in the department of the document on its date."""
    from hivefirm.payroll.employee_history import employees_working_in_department

    if not doc.get("department"):
        return {}
    date = doc.get("posting_date") or frappe.utils.nowdate()
    return {"name": ["in", employees_working_in_department(doc.department, date) or [""]]}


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
    from hivefirm.company.settings import is_enabled

    hidden = set() if is_enabled("use_multiple_organizations") else {"organization"}
    return {df.fieldname for df in frappe.get_meta(DOCTYPE).fields} - hidden
