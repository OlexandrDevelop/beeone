"""Data of the report «Payslip» (ZAR-089): sections, settlements, header and the correctness check.

Source: docs/зарплата/звіт-розрахунковий-листок.md (Групування, Колонки, Перевірка правильності).
"""

import frappe
from frappe.utils import flt, get_first_day, get_last_day, getdate

from beeone_app.payroll.employee_history import state_on
from beeone_app.payroll.work_norm import month_norm

ACCRUAL_DOCTYPE = "Payroll Accrual"
CHECK_TOLERANCE = 0.005
# sections built from the accruals register, by `record_kind`
REGISTER_SECTIONS = ("accrued", "withheld", "employer_contribution")


def _period(pay_period):
    first = get_first_day(getdate(pay_period))
    return first, get_last_day(first)


def _signed_sum(organization, employee, first, last, *, until=None):
    """Balance of the settlements register: receipt − expense of the records of the months up to `first`,
    posted up to `until` (the end of the day, inclusive) or before the month when `until` is None."""
    posting = "posting_date <= %(until)s" if until else "posting_date < %(first)s"
    rows = frappe.db.sql(
        f"""select sum(amount)
        from `tabPayroll Settlements`
        where organization = %(organization)s and employee = %(employee)s
          and pay_period <= %(first)s and {posting}""",
        {"organization": organization, "employee": employee, "first": first, "until": until},
    )
    return flt(rows[0][0] if rows else 0, 2)


def _month_sum(organization, employee, first, last, direction, registrar_type=None):
    """Σ of the records of the month of the sheet, positive for both directions: the payments of the month itself,
    posted in the month or later (the debt of the sheet shrinks by them), and those of earlier months made in the month."""
    conditions = ""
    values = {"organization": organization, "employee": employee, "first": first, "last": last, "direction": direction}
    if registrar_type:
        conditions = " and registrar_type = %(registrar_type)s"
        values["registrar_type"] = registrar_type
    rows = frappe.db.sql(
        f"""select {"-" if direction == "expense" else ""}sum(amount) from `tabPayroll Settlements`
        where organization = %(organization)s and employee = %(employee)s and direction = %(direction)s
          and ((pay_period = %(first)s and posting_date >= %(first)s)
            or (pay_period < %(first)s and posting_date between %(first)s and %(last)s)){conditions}""",
        values,
    )
    return flt(rows[0][0] if rows else 0, 2)


def _accrual_receipt(organization, employee, first):
    """Receipt of the accrual documents for the month of accrual."""
    rows = frappe.db.sql(
        """select sum(amount) from `tabPayroll Settlements`
        where organization = %(organization)s and employee = %(employee)s and direction = 'receipt'
          and registrar_type = %(registrar_type)s and pay_period = %(first)s""",
        {"organization": organization, "employee": employee, "first": first, "registrar_type": ACCRUAL_DOCTYPE},
    )
    return flt(rows[0][0] if rows else 0, 2)


def register_rows(organization, employee, pay_period):
    """{record_kind: [row]} of the accruals register for the month, rows by kind in the order of `calc_order`,
    zero rows left out."""
    first, _last = _period(pay_period)
    records = frappe.db.sql(
        """select r.record_kind, r.earning_kind, k.title as kind_title, coalesce(k.calc_order, 0) as calc_order,
            sum(r.qty) as qty, sum(r.base_amount) as base_amount, sum(r.amount) as amount
        from `tabPayroll Register` r left join `tabEarning Deduction Kind` k on k.name = r.earning_kind
        where r.organization = %(organization)s and r.employee = %(employee)s and r.pay_period = %(first)s
        group by r.record_kind, r.earning_kind, k.title, k.calc_order
        order by coalesce(k.calc_order, 0), r.earning_kind""",
        {"organization": organization, "employee": employee, "first": first},
        as_dict=True,
    )
    sections = {kind: [] for kind in REGISTER_SECTIONS}
    for record in records:
        if record.record_kind not in sections:
            continue
        row = {
            "earning_kind": record.earning_kind,
            "kind_title": record.kind_title,
            "calc_order": record.calc_order,
            "qty": flt(record.qty, 3),
            "base_amount": flt(record.base_amount, 2),
            "amount": flt(record.amount, 2),
        }
        if record.record_kind == "accrued":
            row["base_amount"] = 0  # the base is shown for withholdings and contributions only
        if not (row["qty"] or row["base_amount"] or row["amount"]):
            continue
        sections[record.record_kind].append(row)
    from beeone_app.payroll.writs import KIND, posted_rows

    sections["withheld"] = [r for r in sections["withheld"] if r["earning_kind"] != KIND]
    for record in posted_rows(organization, employee):
        if getdate(record.pay_period) == first:
            sections["withheld"].append({"earning_kind": KIND,
                "kind_title": f"Утримання за виконавчим документом {record.writ_of_execution}",
                "writ_of_execution": record.writ_of_execution, "calc_order": 95,
                "qty": 0, "base_amount": 0, "amount": flt(record.amount, 2)})
    return sections


def section_total(rows):
    return flt(sum(row["amount"] for row in rows), 2)


def settlements(organization, employee, pay_period):
    """The section «Розрахунки»; `overpaid` marks a negative closing debt."""
    first, last = _period(pay_period)
    sections = register_rows(organization, employee, first)
    accrued = section_total(sections["accrued"])
    withheld = section_total(sections["withheld"])
    balance_open = _signed_sum(organization, employee, first, last)
    net_accrued = flt(accrued - withheld, 2)
    paid = _month_sum(organization, employee, first, last, "expense")
    deposited = _month_sum(organization, employee, first, last, 'expense', 'Payroll Deposit')
    paid = flt(paid - deposited, 2)
    balance_close = flt(balance_open + net_accrued - paid - deposited, 2)
    deposit_balance = frappe.db.sql('''select coalesce(sum(
        case when account_cr='662' and subconto_cr_1=%s then amount else 0 end
        - case when account_dr='662' and subconto_dr_1=%s then amount else 0 end),0)
        from `tabLedger Entry` where organization=%s and posting_date<=%s''',
        (employee, employee, organization, last))[0][0]
    return {
        "balance_open": balance_open,
        "net_accrued": net_accrued,
        "paid": paid,
        "deposited": deposited,
        "deposit_balance": flt(deposit_balance, 2),
        "balance_close": balance_close,
        "overpaid": balance_close < 0,
    }


def worked_hours(organization, employee, pay_period):
    """Σ hours of the `worked` marks of the posted timesheets of the month (0 without a timesheet)."""
    first, last = _period(pay_period)
    sheets = frappe.get_all(
        "Timesheet",
        filters={"docstatus": 1, "organization": organization, "period_month": ["between", [first, last]]},
        pluck="name",
        limit_page_length=0,
        ignore_permissions=True,
    )
    if not sheets:
        return 0.0
    rows = frappe.get_all(
        "Timesheet Day",
        filters={"parent": ["in", sheets], "parenttype": "Timesheet", "employee": employee, "mark": "worked"},
        pluck="hours",
        limit_page_length=0,
        ignore_permissions=True,
    )
    return flt(sum(flt(hours) for hours in rows), 2)


def norm_hours(employee, pay_period):
    """Norm of the month by the work schedule valid at the month end (0 without a schedule)."""
    first, last = _period(pay_period)
    state = state_on(employee, last)
    schedule = state and state.get("work_schedule")
    if not schedule:
        return 0.0
    return flt(month_norm(schedule, first.year, first.month)["hours"], 2)


def header(organization, employee, pay_period):
    first, last = _period(pay_period)
    info = frappe.db.get_value("Employee", employee, ["title", "employee_number"], as_dict=True) or {}
    state = state_on(employee, last) or {}
    department, position = state.get("department"), state.get("position")
    return {
        "employee": employee,
        "employee_name": info.get("title"),
        "employee_number": info.get("employee_number"),
        "department": department,
        "department_title": department and frappe.db.get_value("Business Unit", department, "title"),
        "position": position,
        "position_title": position and frappe.db.get_value("Position", position, "title"),
        "organization": organization,
        "worked_hours": worked_hours(organization, employee, first),
        "month_norm": norm_hours(employee, first),
    }


def get_payslip(organization, employee, pay_period, show_contributions=False):
    """The sheet of one employee: header, sections with totals (contributions only on request) and settlements."""
    first, _last = _period(pay_period)
    sections = register_rows(organization, employee, first)
    if not show_contributions:
        sections["employer_contribution"] = []
    return {
        "header": header(organization, employee, first),
        "sections": {kind: {"rows": rows, "total": section_total(rows)} for kind, rows in sections.items()},
        "settlements": settlements(organization, employee, first),
    }


def check_payslip(employee, pay_period, organization=None):
    """Correctness check of the sheet; returns the list of discrepancies (empty when the sheet is right)."""
    first, last = _period(pay_period)
    if not organization:
        organization = frappe.db.get_value("Employee", employee, "organization")
    sections = register_rows(organization, employee, first)
    accrued = section_total(sections["accrued"])
    withheld = section_total(sections["withheld"])
    net = flt(accrued - withheld, 2)
    data = settlements(organization, employee, first)
    problems = []
    if abs(net - data["net_accrued"]) > CHECK_TOLERANCE:
        problems.append({"check": "net_accrued", "expected": net, "actual": data["net_accrued"]})
    receipt = _accrual_receipt(organization, employee, first)
    if abs(net - receipt) > CHECK_TOLERANCE:
        problems.append({"check": "accrual_receipt", "expected": net, "actual": receipt})
    register_balance = _signed_sum(organization, employee, first, last, until=last)
    if abs(data["balance_close"] - register_balance) > CHECK_TOLERANCE:
        problems.append({"check": "balance_close", "expected": data["balance_close"], "actual": register_balance})
    return problems
