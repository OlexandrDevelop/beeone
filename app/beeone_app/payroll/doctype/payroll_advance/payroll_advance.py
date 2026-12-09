# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Payroll Advance document, «Розрахунок авансу» (user 2026-11-25, as the preliminary calculation of
1С «Начисление зарплаты» with «ПредварительныйРасчет»).

Source: docs/зарплата/розрахунок-авансу.md. The salary of the first part of the month (up to `period_end`, the 15th by
default): rate × worked hours / norm hours of the month, the PIT and the military levy at the rates of the month, the net
pay. The document writes no movements: the salary of the whole month is accrued by «Нарахування зарплати»; the advance is
paid by a payment statement made from it (the payout lowers the debt to the employee, which may go below zero until the
month is accrued).
"""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "АВ"
DOCTYPE = "Payroll Advance"
ADVANCE_DAY = 15
CENT = Decimal("0.01")


def _money(value) -> float:
    return float(Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP))


def default_period_end(pay_period):
    start = getdate(pay_period).replace(day=1)
    return start.replace(day=ADVANCE_DAY)


def _rate(kind, period, employee=None):
    from beeone_app.payroll.hr_rates import manual_rate
    from beeone_app.payroll.rates import rate_for_month

    manual = manual_rate(employee, kind, period)
    if manual is not None:
        return manual  # the rate corrected in the HR order
    try:
        return Decimal(str(rate_for_month(kind, period.year, period.month)["rate"] or 0))
    except Exception:
        return Decimal(0)


def _salary_plan(employee, on_date):
    """The monthly salary of the employee by the planned earnings of the kinds «Оклад» on the date."""
    from beeone_app.payroll.planned import planned_on

    total = Decimal(0)
    for plan in planned_on(employee, on_date):
        if frappe.db.get_value("Earning Deduction Kind", plan["earning_kind"], "calc_method") == "salary":
            total += Decimal(str(plan["amount"] or 0))
    return total


def _hours(employee, start, end, norm_end):
    """(worked hours from `start` to `end`, norm hours of the month) by the schedule of the days of employment; the
    posted timesheet days of the part of the month are taken instead when there are any."""
    from beeone_app.payroll.calc.salary import _schedule
    from beeone_app.payroll.employee_history import history
    from beeone_app.payroll.work_norm import day_hours, month_norm

    schedule = _schedule(employee, norm_end)
    if not schedule:
        return Decimal(0), Decimal(0)
    norm = Decimal(str(month_norm(schedule, start.year, start.month)["hours"]))
    days = frappe.db.sql(
        """select d.mark, d.hours, d.overtime_hours from `tabTimesheet Day` d join `tabTimesheet` t on t.name = d.parent
        where t.docstatus = 1 and d.employee = %s and d.work_date between %s and %s""",
        (employee, start, end),
        as_dict=True,
    )
    if days:
        worked = sum(Decimal(str(flt(d.hours) - flt(d.overtime_hours))) for d in days if d.mark == "worked")
        return worked, norm
    records = [r for r in history(employee) if getdate(r["period"]) <= end]
    worked = Decimal(0)
    for index, record in enumerate(records):
        if not record["is_working"]:
            continue
        day = max(getdate(record["period"]), start)
        # the day of a dismissal is the last working day (КЗпП ст. 47)
        last = end if index + 1 >= len(records) else min(
            end, getdate(records[index + 1]["period"]) - timedelta(days=1 if records[index + 1]["is_working"] else 0))
        while day <= last:
            worked += Decimal(str(day_hours(schedule, day)))
            day += timedelta(days=1)
    return worked, norm


def employee_row(doc, employee):
    """The advance of one employee: accrued for the part of the month, PIT, military levy, net pay."""
    start = getdate(doc.pay_period).replace(day=1)
    end = getdate(doc.period_end or default_period_end(start))
    from frappe.utils import get_last_day

    salary = _salary_plan(employee, end)
    worked, norm = _hours(employee, start, end, get_last_day(start))
    accrued = Decimal(0) if norm <= 0 or salary <= 0 else min(salary * worked / norm, salary)
    accrued = Decimal(str(_money(accrued)))
    pit = Decimal(str(_money(accrued * _rate("pit", start, employee) / 100)))
    levy = Decimal(str(_money(accrued * _rate("military_levy", start, employee) / 100)))
    return {"employee": employee, "salary": float(salary), "worked_hours": float(worked), "norm_hours": float(norm),
            "accrued": float(accrued), "pit": float(pit), "military_levy": float(levy), "net_pay": float(accrued - pit - levy)}


def advance_employees(doc):
    """The employees of the organization (and the department) who worked on a day of the part of the month."""
    from beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_form import working_employees
    from beeone_app.payroll.employee_history import state_on

    start = getdate(doc.pay_period).replace(day=1)
    end = getdate(doc.period_end or default_period_end(start))
    result = []
    for employee in sorted(working_employees(frappe._dict(organization=doc.organization, pay_period=start))):
        day = start
        while day <= end:
            state = state_on(employee, day)
            if state and state["is_working"] and (not doc.get("department") or state["department"] == doc.department):
                result.append(employee)
                break
            day += timedelta(days=1)
    return result


class PayrollAdvance(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        if self.pay_period:
            self.pay_period = getdate(self.pay_period).replace(day=1)
            if not self.period_end:
                self.period_end = default_period_end(self.pay_period)
            elif getdate(self.period_end).replace(day=1) != self.pay_period:
                frappe.throw(_("Кінець періоду авансу має бути в місяці розрахунку"), frappe.ValidationError)
        seen = set()
        for row in self.get("employees") or []:
            if row.employee in seen:
                frappe.throw(_("Співробітник „{0}“ повторюється (рядок {1})").format(row.employee, row.idx), frappe.ValidationError)
            seen.add(row.employee)
            row.net_pay = _money(flt(row.accrued) - flt(row.pit) - flt(row.military_levy))
        self.total_accrued = _money(sum(flt(r.accrued) for r in self.get("employees") or []))
        self.total_withheld = _money(sum(flt(r.pit) + flt(r.military_levy) for r in self.get("employees") or []))
        self.total_net = _money(sum(flt(r.net_pay) for r in self.get("employees") or []))

    def before_submit(self):
        if not any(flt(r.net_pay) > 0 for r in self.get("employees") or []):
            frappe.throw(_("Немає сум авансу до виплати"), frappe.ValidationError)

    def make_movements(self):
        return {}

    @frappe.whitelist()
    def fill(self):
        """«Заповнити»: every employee of the part of the month with the advance counted."""
        self.set("employees", [])
        for employee in advance_employees(self):
            row = employee_row(self, employee)
            if row["accrued"] > 0:
                self.append("employees", row)
        self.validate()
        return self


@frappe.whitelist()
def make_statements(name):
    """Draft payment statements of the advance: one per payout method of the employees (card / cash), filled by the net
    pay; the existing statements of the advance are kept."""
    advance = frappe.get_doc(DOCTYPE, name)
    advance.check_permission("read")
    if advance.docstatus != 1:
        frappe.throw(_("Розрахунок авансу не проведено"), frappe.ValidationError)
    existing = set(frappe.get_all("Payroll Statement", filters={"payroll_advance": name}, pluck="payout_method"))
    groups = {}
    for row in advance.employees:
        if flt(row.net_pay) > 0:
            groups.setdefault(frappe.db.get_value("Employee", row.employee, "payout_method") or "card", []).append(row)
    made = []
    for method, rows in groups.items():
        if method in existing:
            continue
        statement = frappe.new_doc("Payroll Statement")
        statement.organization = advance.organization
        statement.pay_period = advance.pay_period
        statement.posting_date = frappe.utils.nowdate() if getdate(frappe.utils.nowdate()) >= getdate(advance.posting_date) else advance.posting_date
        statement.payroll_advance = name
        statement.payout_method = method
        if method == "card":
            statement.cash_account_type = "Bank Account"
            statement.cash_account = frappe.db.get_value(
                "Bank Account", {"owner_doctype": "Organization", "owner": advance.organization, "is_closed": 0}, "name", order_by="creation")
        else:
            statement.cash_account_type = "Cash Box"
            statement.cash_account = frappe.db.get_value("Cash Box", {"organization": advance.organization}, "name", order_by="creation")
        statement.comment = _("Аванс за {0}").format(getdate(advance.pay_period).strftime("%m.%Y"))
        for row in rows:
            iban = frappe.db.get_value("Employee", row.employee, "iban") if frappe.get_meta("Employee").has_field("iban") else None
            statement.append("employees", {"employee": row.employee, "amount": row.net_pay, "iban": iban})
        statement.insert()
        made.append(statement.name)
    return made
