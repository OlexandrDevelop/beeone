# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Payroll Accrual: algorithm А1 «Заповнення» and «Підібрати співробітників» (ZAR-051).

Source: docs/зарплата/нарахування-зарплати.md (Алгоритми › А1). The functions change ``doc.accruals`` in place and
never save; they return the warning texts of the employees without planned earnings.
"""

import json
from datetime import timedelta

import frappe
from frappe.utils import flt, getdate

from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import (
    apply_salary,
    apply_hourly,
    hr_department,
    month_end,
    month_start,
    working_employees,
)
from beeone_app.payroll.planned import DOCTYPE as PLANNED
from beeone_app.payroll.planned import FIELDS as PLANNED_FIELDS
from beeone_app.payroll.planned import warning_text

KIND = "Earning Deduction Kind"
ROW_FIELDS = ("employee", "earning_kind", "qty", "rate", "amount", "department", "business_line", "income_expense_item", "is_manual",
              "date_from", "date_to")


def _worked_in_department(employee, department, start, end):
    """True when the employee was working in the unit on at least one day of the month."""
    state = None
    for record in frappe.get_all(
        "Employee History",
        filters={"employee": employee, "period": ["<=", end]},
        fields=["period", "is_working", "department"],
        order_by="period asc, creation asc",
        limit_page_length=0,
    ):
        if getdate(record.period) <= start:
            state = record
        elif record.is_working and record.department == department:
            return True
    return bool(state and state.is_working and state.department == department)


def candidates(doc):
    """Employees of the organization (and the unit, when set) who worked on at least one day of the pay period."""
    employees = sorted(working_employees(doc))
    if doc.get("department") and doc.get("pay_period"):
        start, end = month_start(doc.pay_period), month_end(doc.pay_period)
        employees = [e for e in employees if _worked_in_department(e, doc.department, start, end)]
    return employees


def _default_business_line():
    """The main business line: the setting when BeeOne Settings has it, otherwise the oldest live line."""
    from beeone_app.company.settings import DOCTYPE as SETTINGS

    if frappe.get_meta(SETTINGS).has_field("default_business_line"):
        from beeone_app.company.settings import get_setting

        value = get_setting("default_business_line")
        if value:
            return value
    lines = frappe.get_all(
        "Business Line", filters={"deletion_mark": 0}, pluck="name", order_by="creation asc", limit_page_length=1
    )
    return lines[0] if lines else None


def _plan_date(doc, employee):
    from beeone_app.payroll.planned import plan_day

    return plan_day(employee, doc.pay_period)


# the methods whose rows are split by the periods of the planned rate inside the month (1C: «Оклад» per period)
SPLIT_METHODS = ("salary", "hourly")
# T-2830: the kinds of pay for the worked time that are indexed (docs/зарплата/індексація.md, «Нарахування»)
INDEXED_METHODS = ("salary", "hourly", "piecework")


def _plan_records(employee, on_date):
    """{kind: [record]} of the planned earnings of the employee not after the date, oldest first."""
    records = {}
    for row in frappe.get_all(
        PLANNED,
        filters={"employee": employee, "period": ("<=", on_date)},
        fields=PLANNED_FIELDS,
        order_by="period asc, creation asc",
        limit_page_length=0,
    ):
        records.setdefault(row["earning_kind"], []).append(row)
    return records


def _periods(records, start, on_date):
    """[(record, date_from, date_to)] of the active records of a kind in force inside [start, on_date]: a record dated
    inside the month ends the one before it the day before (an inactive record stops the kind); None when no record of
    the kind is dated inside the month, so the record in force on the date covers the whole month as before."""
    if not any(getdate(r["period"]) > start for r in records):
        return None
    changes = []  # (first day, record), one per day: the latest record of a day wins
    for record in records:
        day = max(getdate(record["period"]), start)
        if changes and changes[-1][0] == day:
            changes[-1] = (day, record)
        else:
            changes.append((day, record))
    periods = []
    for index, (day, record) in enumerate(changes):
        end = changes[index + 1][0] - timedelta(days=1) if index + 1 < len(changes) else on_date
        if record["is_active"]:
            periods.append((record, day, end))
    return periods


def _employee_rows(doc, employee, business_line):
    """Rows of the employee by its planned earnings; None when it has no planned earnings at all.

    A salary or hourly kind whose planned record changes inside the month (a transfer from the 15th with a new «Оклад»)
    gives one row per period with the rate of that period and its ``date_from`` / ``date_to``, as 1C does."""
    on_date = getdate(_plan_date(doc, employee))
    start = month_start(doc.pay_period)
    from beeone_app.payroll.calc.special_hours import KINDS as SPECIAL_HOUR_KINDS

    planned, rows = False, []
    for kind_name, records in _plan_records(employee, on_date).items():
        kind = frappe.db.get_value(KIND, kind_name, ["earning_class", "calc_method", "income_expense_item"], as_dict=True)
        periods = _periods(records, start, on_date) if kind and kind.calc_method in SPLIT_METHODS else None
        if periods is None:
            latest = records[-1]
            periods = [(latest, None, None)] if latest["is_active"] else []
        planned = planned or bool(periods)
        if kind_name in SPECIAL_HOUR_KINDS:
            continue  # These quantities and amounts come from the timesheet, not a fixed recurring plan.
        if not kind or kind.earning_class != "accrual":
            continue  # planned deductions are handled by ZAR-062
        for plan, date_from, date_to in periods:
            rows.append(_plan_row(doc, employee, business_line, kind_name, kind, plan, date_from, date_to))
    return rows if planned else None


def _plan_row(doc, employee, business_line, kind_name, kind, plan, date_from=None, date_to=None):
    rate = flt(plan["amount"])
    return {
        "employee": employee,
        "earning_kind": kind_name,
        "qty": 0,
        "rate": rate,
        "amount": flt(rate, 2) if kind.calc_method == "fixed" else 0,
        "department": plan["cost_department"]
        or hr_department(employee, doc.pay_period)
        or frappe.db.get_value("Employee", employee, "department"),
        "business_line": plan["business_line"] or business_line,
        "income_expense_item": plan["income_expense_item"] or kind.income_expense_item,
        "is_manual": 1 if kind.calc_method == "manual" else 0,
        "date_from": date_from,
        "date_to": date_to,
    }


def _sort_key(titles, orders):
    def key(row):
        return (titles.get(row["employee"]) or "", orders.get(row["earning_kind"]) or 0)

    return key


def _calculate(doc, rows):
    """А2: qty and amount of the «Оклад» rows made from the plan (worked time of the month); other rows are kept."""
    for row in rows:
        if row.get("is_manual") or row.get("name"):
            continue
        holder = frappe._dict(row)
        apply_salary(doc, holder)
        apply_hourly(doc, holder)
        row.update({f: holder.get(f) for f in ("qty", "amount")})
    from beeone_app.payroll.calc.special_hours import accrual_rows

    return rows + _indexation_rows(doc, rows) + accrual_rows(doc, rows)


def _indexation_rows(doc, rows):
    """Індексація (docs/зарплата/індексація.md): a row of the kind with the method «Індексація» for every employee with a
    row of pay for the worked time (T-2830: «Оклад», «Погодинна», «Відрядна»), when the indexation of the month is above
    zero and the employee has no row of the kind yet."""
    kind = frappe.db.get_value(KIND, {"calc_method": "indexation", "earning_class": "accrual"}, "name")
    if not kind or not doc.get("pay_period"):
        return []
    from beeone_app.payroll.calc.indexation import calc_indexation
    from beeone_app.payroll.calc.salary import calc_salary

    pay_kinds = set(frappe.get_all(KIND, filters={"calc_method": ("in", INDEXED_METHODS), "earning_class": "accrual"},
                                   pluck="name"))
    have = {r["employee"] for r in rows if r.get("earning_kind") == kind}
    added = []
    for employee in sorted({r["employee"] for r in rows if r.get("earning_kind") in pay_kinds} - have):
        pay_rows = [r for r in rows if r["employee"] == employee and r.get("earning_kind") in pay_kinds]
        amount = sum(flt(r.get("amount")) for r in pay_rows)
        if amount <= 0:
            continue
        time = calc_salary(employee, 0, doc.pay_period, doc.get("organization"))
        result = calc_indexation(employee, doc.pay_period, doc.get("organization"), amount, time["worked"], time["norm"])
        if result["amount"] <= 0:
            continue
        first = pay_rows[0]
        added.append({"employee": employee, "earning_kind": kind, "qty": 0, "rate": result["percent"],
                      "amount": result["amount"], "department": first.get("department"),
                      "business_line": first.get("business_line"),
                      "income_expense_item": frappe.db.get_value(KIND, kind, "income_expense_item") or first.get("income_expense_item"),
                      "is_manual": 0})
    return added


def _store(doc, rows):
    rows = _calculate(doc, rows)
    titles = {e: frappe.db.get_value("Employee", e, "title") for e in {r["employee"] for r in rows}}
    orders = {k: frappe.db.get_value(KIND, k, "calc_order") for k in {r["earning_kind"] for r in rows}}
    rows = sorted(rows, key=_sort_key(titles, orders))
    doc.set("accruals", [])
    for row in rows:
        doc.append("accruals", row)
    from beeone_app.payroll.calc.min_wage import rebuild

    rebuild(doc)  # T-2597: А4а, after the rows it compares
    doc.needs_recalc = 1  # «Розрахувати утримання» (ZAR-065) is run on the flag


def _existing(doc, keep):
    return [{f: row.get(f) for f in (*ROW_FIELDS, "name")} for row in doc.get("accruals") or [] if keep(row)]


def _warnings(missing):
    return [warning_text(employee) for employee in missing]


def fill_accruals(doc):
    """А1: replace the rows that were not changed by hand with the rows by planned earnings of the employees."""
    manual = _existing(doc, lambda row: row.get("is_manual"))
    taken = {(r["employee"], r["earning_kind"]) for r in manual}
    business_line = _default_business_line()
    rows, missing = list(manual), []
    for employee in candidates(doc):
        planned = _employee_rows(doc, employee, business_line)
        absent = _absence_rows(doc, employee, business_line)
        if planned is None and not absent:
            missing.append(employee)
            continue
        rows.extend(r for r in (planned or []) + absent if (r["employee"], r["earning_kind"]) not in taken)
    _store(doc, rows)
    return _warnings(missing)


def _absence_rows(doc, employee, business_line):
    """Rows of the posted vacations and sick leaves of the employee for the month (відпустка.md, лікарняний.md)."""
    from beeone_app.payroll.absences import accrual_rows

    department = hr_department(employee, doc.pay_period) or frappe.db.get_value("Employee", employee, "department")
    rows = []
    for row in accrual_rows(doc.organization, employee, doc.pay_period):
        rows.append(
            {
                "employee": employee,
                "earning_kind": row["earning_kind"],
                "qty": row["qty"],
                "rate": 0,
                "amount": row["amount"],
                "department": department,
                "business_line": business_line,
                "income_expense_item": frappe.db.get_value(KIND, row["earning_kind"], "income_expense_item"),
                "is_manual": 0,
            }
        )
    return rows


def add_employees(doc, employees):
    """«Підібрати співробітників»: add the rows of the chosen employees who worked in the month and have none yet."""
    allowed = set(candidates(doc))
    rows = _existing(doc, lambda row: True)
    present = {r["employee"] for r in rows}
    business_line = _default_business_line()
    missing = []
    for employee in dict.fromkeys(employees or []):
        if employee not in allowed or employee in present:
            continue
        planned = _employee_rows(doc, employee, business_line)
        absent = _absence_rows(doc, employee, business_line)
        if planned is None and not absent:
            missing.append(employee)
            continue
        rows.extend((planned or []) + absent)
    _store(doc, rows)
    return _warnings(missing)


def _load(doc):
    doc = json.loads(doc) if isinstance(doc, str) else doc
    return frappe.get_doc(doc)


def _result(doc, warnings):
    return {"accruals": [row.as_dict() for row in doc.accruals], "warnings": warnings, "needs_recalc": doc.needs_recalc}


@frappe.whitelist()
def fill(doc):
    """Command «Заповнити» of the form."""
    doc = _load(doc)
    doc.check_permission("write")
    return _result(doc, fill_accruals(doc))


@frappe.whitelist()
def pickable_employees(doc):
    """Employees offered by the dialog «Підібрати співробітників»."""
    doc = _load(doc)
    doc.check_permission("write")
    return [
        {"name": e, "title": frappe.db.get_value("Employee", e, "title")} for e in candidates(doc)
    ]


@frappe.whitelist()
def pick(doc, employees):
    """Command «Підібрати співробітників» of the form."""
    doc = _load(doc)
    doc.check_permission("write")
    employees = json.loads(employees) if isinstance(employees, str) else employees
    return _result(doc, add_employees(doc, employees))
