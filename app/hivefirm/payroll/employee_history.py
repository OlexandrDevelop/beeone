"""Employee History queries and chronology control (ZAR-014).

Source: docs/зарплата/кадрові-дані.md. The register is written only by registrars (ZAR-016);
``check_chronology`` is called by them before writing and has no bypass right.
"""

import frappe
from frappe import _
from frappe.utils import formatdate, getdate

DOCTYPE = "Employee History"
STATE_FIELDS = ["is_working", "department", "position", "employment_type", "period"]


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
