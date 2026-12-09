# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Payroll Accrual: behaviour of the header — creation, copy, pay period, organization, department, responsible (ZAR-048).

Source: docs/зарплата/нарахування-зарплати.md (Поведінка полів › Шапка).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.payroll.formdoc import set_value, append_row

DOCTYPE = "Payroll Accrual"
TABLES = ("accruals", "deductions", "contributions", "employee_totals")
CONFIRM_CLEAR = "Таблиці будуть очищені"


def month_start(value):
    return frappe.utils.get_first_day(frappe.utils.getdate(value))


def month_end(value):
    return frappe.utils.get_last_day(frappe.utils.getdate(value))


def default_pay_period():
    """Up to and including the 15th the previous month, after it the current one."""
    today = frappe.utils.getdate(frappe.utils.nowdate())
    first = frappe.utils.get_first_day(today)
    return first if today.day > 15 else frappe.utils.add_months(first, -1)


def _user_organization():
    from beeone_app.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _user_employee(organization):
    filters = {"user": frappe.session.user, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    return frappe.db.get_value("Employee", filters, "name")


def _has_rows(doc):
    return any(doc.get(table) for table in TABLES)


def _clear_tables(doc):
    if _has_rows(doc):
        confirm(CONFIRM_CLEAR, key="clear_tables")
        for table in TABLES:
            set_value(doc, table, [])


@on_create(DOCTYPE)
def on_create_payroll_accrual(doc):
    doc.pay_period = default_pay_period()
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _user_organization()
    doc.department = None
    doc.responsible = _user_employee(doc.organization)
    doc.comment = None


@on_copy(DOCTYPE)
def on_copy_payroll_accrual(doc, source):
    doc.owner = None
    doc.posting_time = frappe.utils.nowtime()


@on_change(DOCTYPE, "pay_period")
def on_change_pay_period(doc, row=None):
    if not doc.get("pay_period"):
        return
    _clear_tables(doc)
    start = month_start(doc.pay_period)
    doc.pay_period = start
    posting = doc.get("posting_date")
    # the date follows the month unless it was set by hand (it is not an end of a month)
    if not posting or frappe.utils.getdate(posting) == month_end(posting):
        doc.posting_date = month_end(start)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    if row is not None:
        return
    _clear_tables(doc)
    responsible = doc.get("responsible")
    if responsible and frappe.db.get_value("Employee", responsible, "organization") != doc.get("organization"):
        doc.responsible = None


@on_change(DOCTYPE, "department")
def on_change_department(doc, row=None):
    if row is not None:
        return  # the same column name of the table «Нарахування» is handled below
    _clear_tables(doc)


# ---------------------------------------------------------------- table «Нарахування» (ZAR-049)
TABLE = "accruals"
KIND = "Earning Deduction Kind"
BASE_METHODS = ("fixed", "salary", "sales_percent", "percent_of_base", "manual", "indexation")
QTY_METHODS = ("salary", "hourly", "piecework")
RATE_METHODS = ("salary", "hourly", "piecework", "fixed", "sales_percent", "percent_of_base")


def allowed_calc_methods():
    """Calculation methods an accrual row may use; hourly and piecework depend on functional options."""
    from beeone_app.company.settings import is_enabled

    methods = list(BASE_METHODS)
    if is_enabled("use_time_tracking"):
        methods.append("hourly")
    if is_enabled("use_piecework"):
        methods.append("piecework")
    return methods


def working_employees(doc):
    """Names of the employees of the organization who worked on at least one day of the pay period."""
    organization = doc.get("organization")
    if not organization:
        return set()
    employees = frappe.get_all("Employee", filters={"organization": organization}, pluck="name", limit_page_length=0)
    if not employees:
        return set()
    if not doc.get("pay_period"):
        return set(employees)
    start, end = month_start(doc.pay_period), month_end(doc.pay_period)
    records = frappe.get_all(
        "Employee History",
        filters={"employee": ["in", employees], "period": ["<=", end]},
        fields=["employee", "period", "is_working"],
        order_by="period asc, creation asc",
        limit_page_length=0,
    )
    working = {}
    for record in records:
        if frappe.utils.getdate(record.period) <= start:
            working[record.employee] = bool(record.is_working)
        elif record.is_working:
            working[record.employee] = True
    return {name for name, state in working.items() if state}


def _row_value(row, fieldname):
    return row.get(fieldname) if row is not None else None


@choice(DOCTYPE, "accruals.employee", message="Співробітник „{значення}“ не працював у цьому місяці")
def choose_employee(doc, row=None):
    return {"name": ["in", sorted(working_employees(doc)) or [""]]}


@choice(DOCTYPE, "accruals.earning_kind", message="Вид „{значення}“ не є нарахуванням")
def choose_kind(doc, row=None):
    return {"earning_class": "accrual", "calc_method": ["in", allowed_calc_methods()], "deletion_mark": 0}


@choice(DOCTYPE, "accruals.department", message="Підрозділ витрат має бути підрозділом")
def choose_department(doc, row=None):
    return {"unit_type": "department", "deletion_mark": 0}


@choice(DOCTYPE, "accruals.business_line", message="Напрям діяльності позначено на видалення")
def choose_business_line(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "accruals.income_expense_item", message="Стаття „{значення}“ не є статтею витрат")
def choose_item(doc, row=None):
    return {"item_kind": "expense"}


ORDER_STATES = ("planned", "in_progress", "completed")


@choice(DOCTYPE, "accruals.production_order", message="Замовлення на виробництво „{значення}“ недоступне")
def choose_production_order(doc, row=None):
    """ZAR-066: orders of the organization of the document in the states «Планується», «У виробництві», «Виконано»."""
    return {"organization": doc.get("organization") or "", "state": ["in", list(ORDER_STATES)]}


@on_change(DOCTYPE, "accruals.production_order")
def on_change_row_production_order(doc, row=None):
    """The costs of the row and the share of the contribution go to the WIP; department and business line stay."""
    _redistribute_contributions(doc, row)


def _method(kind):
    return frappe.db.get_value(KIND, kind, "calc_method") if kind else None


def visible_row_fields(doc, row):
    """Columns among {"qty", "rate", "production_order"} shown for the calculation method of the kind of the row."""
    method = _method(_row_value(row, "earning_kind"))
    fields = set()
    from beeone_app.company.settings import is_enabled

    if is_enabled("use_production"):
        fields.add("production_order")
    if method in QTY_METHODS:
        fields.add("qty")
    if method in RATE_METHODS:
        fields.add("rate")
    return fields


def _plan_day(employee, period):
    from beeone_app.payroll.planned import plan_day

    return plan_day(employee, period)


def planned_record(employee, kind, period):
    """The planned record of the employee and kind valid at the end of the month, or None."""
    if not (employee and kind and period):
        return None
    records = frappe.get_all(
        "Planned Earnings",
        filters={"employee": employee, "earning_kind": kind, "period": ["<=", _plan_day(employee, period)]},
        fields=["is_active", "amount", "cost_department", "business_line", "income_expense_item"],
        order_by="period desc, creation desc",
        limit_page_length=1,
    )
    return records[0] if records and records[0].is_active else None


def hr_department(employee, period):
    """The unit of the employee at the end of the month from the HR data."""
    records = frappe.get_all(
        "Employee History",
        filters={"employee": employee, "period": ["<=", month_end(period)], "department": ["is", "set"]},
        pluck="department",
        order_by="period desc, creation desc",
        limit_page_length=1,
    )
    return records[0] if records else None


def _mark_recalc(doc):
    doc.needs_recalc = 1


@on_change(DOCTYPE, "accruals.employee")
def on_change_row_employee(doc, row=None):
    if row is None:
        return
    employee, kind, period = row.get("employee"), row.get("earning_kind"), doc.get("pay_period")
    if employee and period:
        plan = planned_record(employee, kind, period)
        department = (plan and plan.cost_department) or hr_department(employee, period)
        item = (plan and plan.income_expense_item) or (
            frappe.db.get_value(KIND, kind, "income_expense_item") if kind else None
        )
        if department:
            row.department = department
        if plan and plan.business_line:
            row.business_line = plan.business_line
        if item:
            row.income_expense_item = item
        if plan and "rate" in visible_row_fields(doc, row):
            row.rate = plan.amount
    apply_piecework(doc, row)
    apply_salary(doc, row)
    apply_hourly(doc, row)
    apply_sales_percent(doc, row)
    apply_percent_of_base(doc, row)
    _cascade_percent_of_base(doc, row)
    _mark_recalc(doc)


@on_change(DOCTYPE, "accruals.earning_kind")
def on_change_row_kind(doc, row=None):
    if row is None:
        return
    kind = row.get("earning_kind")
    visible = visible_row_fields(doc, row)
    if "qty" not in visible:
        row.qty = 0
    if "rate" not in visible:
        row.rate = 0
    method = _method(kind)
    if method == "manual":
        row.amount = 0
        row.is_manual = 1
    else:
        _recalculate_amount(row, method)
    item = frappe.db.get_value(KIND, kind, "income_expense_item") if kind else None
    if item:
        row.income_expense_item = item
    if "rate" in visible and not row.get("rate") and row.get("employee") and doc.get("pay_period"):
        plan = planned_record(row.employee, kind, doc.pay_period)
        if plan:
            row.rate = plan.amount
    apply_piecework(doc, row)
    apply_salary(doc, row)
    apply_hourly(doc, row)
    apply_sales_percent(doc, row)
    apply_percent_of_base(doc, row)
    _cascade_percent_of_base(doc, row)


def apply_percent_of_base(doc, row, recalc_qty=True):
    """А4 (ZAR-056): qty = Σ amount of the base kinds of the employee in the document, amount = round(qty × percent / 100, 2)."""
    from beeone_app.payroll.calc.percent_of_base import apply_percent_of_base as apply

    apply(doc, row, recalc_qty)


def _cascade_percent_of_base(doc, row):
    """A change of a row recalculates the non-manual «Відсоток від бази» rows of the employee by ``calc_order``."""
    if row is None or not row.get("employee"):
        return
    from beeone_app.payroll.calc.percent_of_base import recalc_dependents

    recalc_dependents(doc, row.employee, changed=row)


def _set_if_field(row, fieldname, value):
    """Sets a service column that exists in the meta of the row (``production_order`` — ZAR-066, ``source_documents``)."""
    if row.meta.has_field(fieldname):
        set_value(row, fieldname, value)


def apply_piecework(doc, row):
    """А4 (ZAR-054): qty and amount of a «Відрядна» row from the posted piecework orders «Виконано» of the month.

    The orders of different production orders go to separate rows: the row gets the first group, a new row is added for
    each of the others. A row without orders is left as it is (a zero row is not created)."""
    if row is None or _method(row.get("earning_kind")) != "piecework":
        return
    employee, period = row.get("employee"), doc.get("pay_period")
    if not (employee and period and doc.get("organization")):
        return
    import json

    from beeone_app.payroll.calc.piecework import piecework_groups

    groups = piecework_groups(employee, period, doc.organization)
    if not groups:
        return
    # rows of the same employee and kind that already carry a group are not duplicated
    taken = {
        r.get("production_order") if r.meta.has_field("production_order") else None
        for r in doc.get(TABLE) or []
        if r is not row and r.get("employee") == employee and r.get("earning_kind") == row.earning_kind
    }
    first, rest = groups[0], groups[1:]
    row.qty, row.amount = first["qty"], first["amount"]
    _set_if_field(row, "production_order", first["production_order"])
    _set_if_field(row, "source_documents", json.dumps(first["orders"]))
    for group in rest:
        if group["production_order"] in taken:
            continue
        values = {f: row.get(f) for f in ("employee", "earning_kind", "rate", "department", "business_line", "income_expense_item")}
        new = append_row(doc, TABLE, {**values, "qty": group["qty"], "amount": group["amount"], "is_manual": 0})
        _set_if_field(new, "production_order", group["production_order"])
        _set_if_field(new, "source_documents", json.dumps(group["orders"]))


def plan_percent(doc, row):
    """Percent of the plan record of the employee and kind valid at the end of the month; 0 without an active record."""
    from beeone_app.payroll.planned import planned_on

    employee, kind, period = row.get("employee"), row.get("earning_kind"), doc.get("pay_period")
    if not (employee and kind and period):
        return 0
    for plan in planned_on(employee, _plan_day(employee, period)):
        if plan["earning_kind"] == kind:
            return frappe.utils.flt(plan.get("percent"))
    return 0


def apply_sales_percent(doc, row, recalc_qty=True):
    """А4 (ZAR-055): qty = revenue without VAT of the month of the responsible employee, amount = round(qty × percent / 100, 2).

    With ``recalc_qty`` false the quantity of the row is kept (a manual change) and only the amount is recalculated."""
    if row is None or _method(row.get("earning_kind")) != "sales_percent":
        return
    from beeone_app.payroll.calc.sales_percent import calc_percent_amount, calc_sales_percent

    employee, period = row.get("employee"), doc.get("pay_period")
    if not (employee and period):
        return
    percent = plan_percent(doc, row)
    if recalc_qty:
        if not doc.get("organization"):
            return
        result = calc_sales_percent(employee, percent, period, doc.organization)
        row.qty, row.amount = result["qty"], result["amount"]
    else:
        row.amount = calc_percent_amount(row.get("qty"), percent)


def apply_salary(doc, row):
    """А2 (ZAR-052): qty (worked hours) and amount of an «Оклад» row from the timesheet or the days of employment.

    An employee without an active salary plan record is not filled; the rate of the row is kept when it was set."""
    if row is None or _method(row.get("earning_kind")) != "salary":
        return
    employee, period = row.get("employee"), doc.get("pay_period")
    if not (employee and period):
        return
    if not row.get("rate") and not planned_record(employee, row.earning_kind, period):
        return
    from beeone_app.payroll.calc.salary import calc_salary

    # a row of a part of the month (the salary changed inside it) counts the hours of its days only
    values = calc_salary(employee, row.get("rate"), period, doc.get("organization"), row.get("date_from"), row.get("date_to"))
    row.qty, row.amount = values["qty"], values["amount"]


def apply_hourly(doc, row):
    """А3 (ZAR-053): qty and amount of an «Погодинна» row from the register «Відпрацьований час» of the month.

    An employee without an active hourly plan record is not filled; the rate of the row is kept when it was set."""
    if row is None or _method(row.get("earning_kind")) != "hourly":
        return
    employee, period = row.get("employee"), doc.get("pay_period")
    if not (employee and period):
        return
    if not row.get("rate") and not planned_record(employee, row.earning_kind, period):
        return
    from beeone_app.payroll.calc.hourly import calc_hourly

    values = calc_hourly(employee, row.get("rate"), period, doc.get("organization"), row.get("date_from"), row.get("date_to"))
    row.qty, row.amount = values["qty"], values["amount"]


def _redistribute_contributions(doc, row):
    """А8 (ZAR-061): the contributions of the employee follow the changed analytics; the totals are kept."""
    _mark_recalc(doc)
    if row is None or not row.get("employee"):
        return
    from beeone_app.payroll.calc.ssc_distribution import redistribute_ssc

    redistribute_ssc(doc, row.employee)


@on_change(DOCTYPE, "accruals.department")
def on_change_row_department(doc, row=None):
    _redistribute_contributions(doc, row)


@on_change(DOCTYPE, "accruals.business_line")
def on_change_row_business_line(doc, row=None):
    _redistribute_contributions(doc, row)


@on_change(DOCTYPE, "accruals.income_expense_item")
def on_change_row_item(doc, row=None):
    _redistribute_contributions(doc, row)


# ---------------------------------------------------------------- table «Нарахування»: qty, rate, amount (ZAR-050)
def _recalculate_amount(row, method):
    """Amount of the row for the methods whose formula needs only the row itself.

    «Оклад», «Продажі %», «% від бази» and «Відрядна» are counted by their own algorithms (ZAR-052…ZAR-056)."""
    if method == "hourly":
        row.amount = frappe.utils.flt(frappe.utils.flt(row.get("qty")) * frappe.utils.flt(row.get("rate")), 2)
    elif method == "fixed":
        row.amount = frappe.utils.flt(row.get("rate"), 2)


@on_change(DOCTYPE, "accruals.qty")
def on_change_row_qty(doc, row=None):
    if row is None:
        return
    _recalculate_amount(row, _method(row.get("earning_kind")))
    apply_sales_percent(doc, row, recalc_qty=False)
    apply_percent_of_base(doc, row, recalc_qty=False)
    row.is_manual = 1
    _cascade_percent_of_base(doc, row)
    _mark_recalc(doc)


@on_change(DOCTYPE, "accruals.rate")
def on_change_row_rate(doc, row=None):
    if row is None:
        return
    _recalculate_amount(row, _method(row.get("earning_kind")))
    apply_salary(doc, row)
    apply_hourly(doc, row)
    row.is_manual = 1
    _cascade_percent_of_base(doc, row)
    _mark_recalc(doc)


@on_change(DOCTYPE, "accruals.amount")
def on_change_row_amount(doc, row=None):
    if row is None:
        return
    row.is_manual = 1
    _cascade_percent_of_base(doc, row)
    _mark_recalc(doc)


@totals(DOCTYPE)
def calc_payroll_accrual_totals(doc):
    flt = frappe.utils.flt
    doc.total_accrued = flt(sum(flt(row.get("amount")) for row in doc.get("accruals") or []), 2)
    doc.total_ssc = flt(sum(flt(row.get("amount")) for row in doc.get("contributions") or []), 2)
    doc.total_withheld = flt(sum(flt(row.get("amount")) for row in doc.get("deductions") or []), 2)
    doc.total_net = flt(doc.total_accrued - doc.total_withheld, 2)
    _update_employee_totals(doc)


def _update_employee_totals(doc):
    """«Підсумки по співробітниках» is rebuilt from the tables on every calculation, sorted by employee title."""
    flt = frappe.utils.flt
    sums = {}
    for table, key in (("accruals", "accrued"), ("deductions", "withheld"), ("contributions", "ssc")):
        for row in doc.get(table) or []:
            if row.get("employee"):
                sums.setdefault(row.employee, {"accrued": 0, "withheld": 0, "ssc": 0})[key] += flt(row.get("amount"))
    titles = {
        r.name: r.title or r.name
        for r in frappe.get_all("Employee", filters={"name": ["in", list(sums) or [""]]}, fields=["name", "title"])
    }
    set_value(doc, "employee_totals", [])
    for employee in sorted(sums, key=lambda e: ((titles.get(e) or e).casefold(), e)):
        values = sums[employee]
        append_row(doc,
            "employee_totals",
            {
                "employee": employee,
                "accrued": flt(values["accrued"], 2),
                "withheld": flt(values["withheld"], 2),
                "net_pay": flt(values["accrued"] - values["withheld"], 2),
                "ssc": flt(values["ssc"], 2),
            },
        )


# ---------------------------------------------------------------- table «Утримання»: base, rate (ZAR-057)
def _recalculate_deduction(doc, row=None):
    if row is None:
        return
    from beeone_app.payroll.calc.pit import recalc_amount

    row.amount = recalc_amount(row.get("base_amount"), row.get("rate_percent"))


DEDUCTION_RATE_METHODS = ("pit", "military_levy", "percent_of_base")


@choice(DOCTYPE, "deductions.employee", message="Співробітника „{значення}“ немає в нарахуваннях")
def choose_deduction_employee(doc, row=None):
    names = sorted({r.get("employee") for r in doc.get("accruals") or [] if r.get("employee")})
    return {"name": ["in", names or [""]]}


@choice(DOCTYPE, "deductions.earning_kind", message="Вид „{значення}“ не є утриманням")
def choose_deduction_kind(doc, row=None):
    return {"earning_class": "deduction", "deletion_mark": 0}


def visible_deduction_fields(doc, row):
    """Columns among {"rate"} of the table «Утримання» shown for the calculation method of the kind."""
    return {"rate"} if _method(_row_value(row, "earning_kind")) in DEDUCTION_RATE_METHODS else set()


def _fill_deduction(doc, row):
    """Base, rate and amount of the row by the calculation method of its kind."""
    if row is None:
        return
    from beeone_app.payroll.calc.military_levy import calc_military_levy
    from beeone_app.payroll.calc.pit import calc_pit, money, recalc_amount

    flt = frappe.utils.flt
    employee, kind = row.get("employee"), row.get("earning_kind")
    method = _method(kind)
    if not (employee and kind and method):
        return
    if method in ("pit", "military_levy"):
        if not doc.get("pay_period"):
            return
        values = (calc_pit if method == "pit" else calc_military_levy)(doc, employee)
        values = values or {"base_amount": 0, "rate_percent": 0, "amount": 0}
        row.base_amount, row.rate_percent, row.amount = values["base_amount"], values["rate_percent"], values["amount"]
        return
    plan = planned_record_any(employee, kind, doc.get("pay_period"))
    if method == "percent_of_base":
        base_kinds = set(frappe.get_all("Earning Deduction Base", filters={"parent": kind}, pluck="base_kind"))
        base = sum(
            flt(r.get("amount"))
            for r in doc.get("accruals") or []
            if r.get("employee") == employee and r.get("earning_kind") in base_kinds
        )
        row.base_amount = flt(base, 2)
        row.rate_percent = flt(plan.percent) if plan else 0
        row.amount = recalc_amount(row.base_amount, row.rate_percent)
    elif method == "fixed":
        row.base_amount, row.rate_percent = 0, 0
        row.amount = flt(plan.amount, 2) if plan else 0
    else:
        row.base_amount, row.rate_percent, row.amount = 0, 0, 0


def planned_record_any(employee, kind, period):
    """The latest active planned record of the employee and kind valid at the end of the month (with percent)."""
    if not (employee and kind and period):
        return None
    records = frappe.get_all(
        "Planned Earnings",
        filters={"employee": employee, "earning_kind": kind, "period": ["<=", _plan_day(employee, period)]},
        fields=["is_active", "amount", "percent"],
        order_by="period desc, creation desc",
        limit_page_length=1,
    )
    return records[0] if records and records[0].is_active else None


@on_change(DOCTYPE, "deductions.employee")
def on_change_deduction_employee(doc, row=None):
    _fill_deduction(doc, row)
    _mark_recalc(doc)


@on_change(DOCTYPE, "deductions.earning_kind")
def on_change_deduction_kind(doc, row=None):
    _fill_deduction(doc, row)
    _mark_recalc(doc)


@on_change(DOCTYPE, "deductions.base_amount")
def on_change_deduction_base(doc, row=None):
    _recalculate_deduction(doc, row)


@on_change(DOCTYPE, "deductions.rate_percent")
def on_change_deduction_rate(doc, row=None):
    _recalculate_deduction(doc, row)


# ---------------------------------------------------------------- table «Внески» (ZAR-063)
@choice(DOCTYPE, "contributions.employee", message="Співробітника „{значення}“ немає серед нарахувань")
def choose_contribution_employee(doc, row=None):
    names = sorted({r.get("employee") for r in doc.get("accruals") or [] if r.get("employee")})
    return {"name": ["in", names or [""]]}


@choice(DOCTYPE, "contributions.earning_kind", message="Вид „{значення}“ не є внеском роботодавця")
def choose_contribution_kind(doc, row=None):
    return {"earning_class": "employer_contribution", "deletion_mark": 0}


def _recalculate_contribution(doc, row=None):
    """The distributed part follows its base proportionally: amount = base × rate / 100, to kopecks."""
    if row is None:
        return
    flt = frappe.utils.flt
    row.amount = flt(flt(row.get("base_amount")) * flt(row.get("rate_percent")) / 100, 2)


@on_change(DOCTYPE, "contributions.base_amount")
def on_change_contribution_base(doc, row=None):
    _recalculate_contribution(doc, row)


@on_change(DOCTYPE, "contributions.rate_percent")
def on_change_contribution_rate(doc, row=None):
    _recalculate_contribution(doc, row)
