"""Employee History queries and chronology control (ZAR-014).

Source: docs/зарплата/кадрові-дані.md. The register is written only by registrars (ZAR-016);
``check_chronology`` is called by them before writing and has no bypass right.
"""

import frappe
from frappe import _
from frappe.utils import formatdate, getdate, nowdate

DOCTYPE = "Employee History"
STATE_FIELDS = ["is_working", "department", "position", "employment_type", "work_schedule", "period"]


def _records(employee):
    return frappe.get_all(
        DOCTYPE,
        filters={"employee": employee},
        fields=["name", "registrar", *STATE_FIELDS],
        order_by="period asc, creation asc",
        ignore_permissions=True,
    )


def history(employee):
    """All records of the employee, oldest first."""
    return _records(employee)


def state_on(employee, date):
    """Latest record with period <= date, or None before the first record."""
    date = getdate(date)
    state = None
    for row in _records(employee):
        if getdate(row["period"]) <= date:
            state = row
        else:
            break
    if state is None:
        return None
    return {key: state[key] for key in STATE_FIELDS}


def employees_working_in_department(department, date):
    """Employees whose state on the date is working in the department."""
    date = getdate(date)
    employees = frappe.get_all(
        DOCTYPE,
        filters={"department": department, "period": ["<=", date]},
        pluck="employee",
        ignore_permissions=True,
    )
    result = []
    for employee in sorted(set(employees)):
        state = state_on(employee, date)
        if state and state["is_working"] and state["department"] == department:
            result.append(employee)
    return result


def check_chronology(employee, period, is_working, document):
    """Reject a record that breaks the history order of the employee.

    ``document`` is the registrar asking; it is accepted for the ZAR-016 call and not used to skip records.
    """
    period = getdate(period)
    rows = _records(employee)
    title = frappe.db.get_value("Employee", employee, "title") or employee

    if any(getdate(r["period"]) > period for r in rows):
        frappe.throw(
            _("Для співробітника „{0}“ є кадровий запис пізніше за {1}").format(
                title, formatdate(period, "dd.mm.yyyy")
            ),
            frappe.ValidationError,
        )

    previous = rows[-1] if rows else None
    if not is_working:
        if previous is None:
            frappe.throw(
                _("Для співробітника „{0}“ немає запису про прийняття на роботу").format(title),
                frappe.ValidationError,
            )
        if not previous["is_working"]:
            frappe.throw(
                _("Співробітника „{0}“ уже звільнено").format(title), frappe.ValidationError
            )


def current_fields(employee, date=None):
    """Current personnel fields of the employee from the history on the date (ZAR-011)."""
    date = getdate(date or nowdate())
    rows = [r for r in _records(employee) if getdate(r["period"]) <= date] if employee else []
    if not rows:
        return {
            "department": None,
            "position": None,
            "state": "not_hired",
            "hire_date": None,
            "dismissal_date": None,
        }
    last = rows[-1]
    hire_date = None
    for row in reversed(rows):
        if not row["is_working"]:
            break
        hire_date = row["period"]
    dismissed = not last["is_working"]
    return {
        "department": last["department"],
        "position": last["position"],
        "state": "dismissed" if dismissed else "working",
        "hire_date": hire_date,
        "dismissal_date": last["period"] if dismissed else None,
    }


def refresh_current_fields(employee):
    """Write the current personnel fields into the Employee card without versioning."""
    values = current_fields(employee)
    if frappe.db.exists("Employee", employee):
        frappe.db.set_value("Employee", employee, values, update_modified=False)
    return values


def dismissed_notes(names):
    """Hook ``link_search_inactive`` of Employee: {name: "dismissed on DD.MM.YYYY"} of the dismissed ones among
    ``names``. The card's current fields (``state``, ``dismissal_date``) follow the history, so an employee hired
    again after a dismissal is working and gets no note."""
    if not names:
        return {}
    rows = frappe.get_all(
        "Employee",
        filters={"name": ["in", list(names)], "state": "dismissed"},
        fields=["name", "dismissal_date"],
        ignore_permissions=True,
    )
    return {
        r.name: _("dismissed on {0}").format(formatdate(r.dismissal_date, "dd.mm.yyyy")) if r.dismissal_date
        else _("dismissed")
        for r in rows
    }


def refresh_all_current_fields():
    """Daily job: a record dated in the future becomes current when its day comes."""
    for employee in frappe.get_all("Employee", pluck="name", ignore_permissions=True):
        refresh_current_fields(employee)
