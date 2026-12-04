# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Test data factories for the payroll subsystem."""

import frappe

from beeone_app.tests.factories import make_tag


def make_position(**values):
    """Create and save a Position with a unique default title."""
    data = {
        "doctype": "Position",
        "title": f"Менеджер з продажу{make_tag()}",
    }
    data.update(values)
    position = frappe.get_doc(data)
    position.insert(ignore_permissions=True)
    return position


def make_work_schedule(**values):
    """Create and save a Work Schedule with a standard 5-day week."""
    data = {
        "doctype": "Work Schedule",
        "title": f"Графік {make_tag()}",
        "schedule_type": "five_day",
        "weekdays": [
            {"weekday": 1, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
            {"weekday": 2, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
            {"weekday": 3, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
            {"weekday": 4, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
            {"weekday": 5, "hours": 8.0, "start_time": "09:00:00", "end_time": "18:00:00"},
            {"weekday": 6, "hours": 0.0},
            {"weekday": 7, "hours": 0.0},
        ],
    }
    data.update(values)
    schedule = frappe.get_doc(data)
    schedule.insert(ignore_permissions=True)
    return schedule


def make_earning_deduction_kind(**values):
    """Create and save an accrual Earning Deduction Kind with a fixed amount.

    Another class has no base flags: a deduction gets a payee, a contribution is ЄСВ 22 %."""
    from beeone_app.tests.factories.finance import make_income_expense_item

    data = {
        "doctype": "Earning Deduction Kind",
        "code": f"kind_{make_tag().lower()}",
        "title": f"Вид нарахування {make_tag()}",
        "earning_class": "accrual",
        "calc_method": "fixed",
        "calc_order": 10,
        "is_taxable": 1,
        "in_ssc_base": 1,
    }
    if "income_expense_item" not in values:
        data["income_expense_item"] = make_income_expense_item().name
    if values.get("earning_class") not in (None, "accrual"):
        # the base flags are for accruals only («Ознака застосовується лише до нарахувань»); a contribution is ЄСВ
        # with its rate («Вкажіть хоча б одну ставку»); a fixed deduction has its payee («Вкажіть отримувача утримання»)
        data.update(is_taxable=0, in_ssc_base=0)
        if values["earning_class"] == "employer_contribution" and "calc_method" not in values:
            data["calc_method"] = "ssc"
            data["rates"] = [{"valid_from": "2016-01-01", "rate_percent": 22}]
        elif values.get("calc_method", data["calc_method"]) in ("fixed", "percent_of_base", "manual") and "payee" not in values:
            from beeone_app.tests.factories.counterparties import make_counterparty

            data["payee"] = make_counterparty(is_other_party=1).name
    data.update(values)
    kind = frappe.get_doc(data)
    kind.insert(ignore_permissions=True)
    return kind


def make_individual_document(**values):
    """Return values of one Individual Document row: a passport book КА 123456 while no individual holds it,
    otherwise КА with a free number (a document belongs to one individual, and committed tests leave theirs)."""
    data = {"kind": "passport_book", "series": "КА", "number": "123456"}
    data.update(values)
    if "number" not in values:
        import random

        while frappe.db.exists("Individual Document", {"parenttype": "Individual", "kind": data["kind"],
                                                       "series": data["series"], "number": data["number"]}):
            data["number"] = f"{random.randint(100000, 999999)}"
    return data


def make_tax_id(birth_date="1990-05-15", gender="male"):
    """Return a valid RNOKPP no Individual holds yet: days since 1899-12-31, 3 random digits, sex digit, check digit."""
    import datetime
    import random

    born = frappe.utils.getdate(birth_date)
    days = (born - datetime.date(1899, 12, 31)).days
    weights = (-1, 5, 7, 9, 4, 6, 10, 5, 7)
    while True:
        sex = random.choice((1, 3, 5, 7, 9) if gender == "male" else (0, 2, 4, 6, 8))
        body = f"{days:05d}{random.randint(0, 999):03d}{sex}"
        code = body + str((sum(int(d) * w for d, w in zip(body, weights)) % 11) % 10)
        if not frappe.db.exists("Individual", {"tax_id": code}):
            return code


def _default_tax_id():
    """The classic 3300712310 while free on this stack, otherwise a unique valid one."""
    if not frappe.db.exists("Individual", {"tax_id": "3300712310"}):
        return "3300712310"
    return make_tax_id()


def make_individual(**values):
    """Create and save an Individual (Іваненко Петро Олексійович) with one passport row."""
    data = {
        "doctype": "Individual",
        "last_name": "Іваненко",
        "first_name": "Петро",
        "middle_name": "Олексійович",
        "birth_date": "1990-05-15",
        "gender": "male",
        "tax_id": _default_tax_id(),
        "documents": [make_individual_document()],
    }
    data.update(values)
    person = frappe.get_doc(data)
    person.insert(ignore_permissions=True)
    return person


def make_employee(**values):
    """Create and save an Employee: a new individual, a new organization, main place of work."""
    from beeone_app.tests.factories.company import make_organization

    data = {
        "doctype": "Employee",
        "employment_type": "main",
        "payout_method": "cash",
    }
    if "individual" not in values:
        data["individual"] = make_individual().name
    if "organization" not in values:
        data["organization"] = make_organization().name
    data.update(values)
    employee = frappe.get_doc(data)
    employee.insert(ignore_permissions=True)
    return employee


def make_payroll_accrual(**values):
    """Create and save a Payroll Accrual for March 2026: payroll on, a new organization unless given, empty tables."""
    from beeone_app.tests.factories.company import enable_options, make_organization

    enable_options("use_payroll")
    data = {
        "doctype": "Payroll Accrual",
        "pay_period": "2026-03-01",
        "posting_date": "2026-03-31",
    }
    if "organization" not in values:
        data["organization"] = make_organization().name
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def add_accrual_row(doc, employee, kind, amount, **analytics):
    """Append an accrual row; department, business line and income/expense item default to new records."""
    from beeone_app.tests.factories.company import make_business_unit
    from beeone_app.tests.factories.finance import make_business_line, make_income_expense_item

    row = {
        "employee": employee,
        "earning_kind": kind,
        "amount": amount,
        "department": make_business_unit(unit_type="department").name,
        "business_line": make_business_line().name,
        "income_expense_item": make_income_expense_item().name,
    }
    row.update(analytics)
    return doc.append("accruals", row)


def make_payroll_statement(**values):
    """Create and save a Payroll Statement for March 2026 paid in cash: a new organization unless given.

    The cash account is a Cash Box of the organization unless given; the table is empty; payroll is switched on.
    """
    from beeone_app.tests.factories.company import enable_options, make_cash_box, make_organization

    enable_options("use_payroll")
    data = {
        "doctype": "Payroll Statement",
        "pay_period": "2026-03-01",
        "posting_date": "2026-03-31",
        "payout_method": "cash",
        "cash_account_type": "Cash Box",
    }
    if "organization" not in values:
        data["organization"] = make_organization().name
    data.update(values)
    if "cash_account" not in data:
        data["cash_account"] = make_cash_box(organization=data["organization"]).name
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def add_statement_row(doc, employee, amount, **values):
    """Append a row of an employee with the amount to the statement."""
    row = {"employee": employee, "amount": amount}
    row.update(values)
    return doc.append("employees", row)


def make_employee_history(**values):
    """Create and save an Employee History record: a new employee, 2026-01-01, working.

    The register is subordinate to a registrar, so the record is written the way a RecordSet writes it.
    """
    data = {
        "doctype": "Employee History",
        "period": "2026-01-01",
        "is_working": 1,
        "employment_type": "main",
        "registrar": "test",
    }
    if "employee" not in values:
        data["employee"] = make_employee().name
    data.update(values)
    doc = frappe.get_doc(data)
    previous = frappe.flags.get("beeone_register_write")
    frappe.flags.beeone_register_write = True
    try:
        doc.insert(ignore_permissions=True)
    finally:
        frappe.flags.beeone_register_write = previous
    return doc


def make_payroll_settlements_row(**values):
    """Post one movement into «Payroll Settlements» by a test registrar and return the registrar.

    `kind` is 'receipt' (Прихід, нараховано) or 'expense' (Видаток, виплачено); the amount of an expense is stored
    with a minus sign. Defaults: a new organization, a new employee of it, pay_period 2026-03-01, amount 15400,
    kind receipt, movement date 2026-03-31. `date` is the movement date; the other values are the dimensions.
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.utils import get_datetime, getdate

    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.inventory import put_record

    data = dict(values)
    kind = data.pop("kind", "receipt")
    day = getdate(data.pop("date", "2026-03-31"))
    if "organization" not in data:
        data["organization"] = make_organization().name
    if "employee" not in data:
        data["employee"] = make_employee(organization=data["organization"]).name
    data.setdefault("pay_period", "2026-03-01")
    data.setdefault("amount", 15400)
    moment = Moment(day, timedelta(0), get_datetime(day), "")
    return put_record("Payroll Settlements", kind, moment=moment, **data)


def make_planned_earnings(**values):
    """Create and save a Planned Earnings record: a new employee, a new salary kind, the 1st of this month, 20000."""
    data = {
        "doctype": "Planned Earnings",
        "period": frappe.utils.get_first_day(frappe.utils.today()).isoformat(),
        "is_active": 1,
        "amount": 20000,
    }
    if "employee" not in values:
        data["employee"] = make_employee().name
    if "earning_kind" not in values:
        data["earning_kind"] = make_earning_deduction_kind(calc_method="salary").name
    data.update(values)
    doc = frappe.get_doc(data)
    doc.insert(ignore_permissions=True)
    return doc


def make_payroll_register_row(**values):
    """Post one movement (Прихід) into «Payroll Register» by a test registrar and return the registrar.

    Defaults: a new organization, a new employee of it, a new accrual kind, pay_period 2026-03-01, record_kind
    accrued, amount 1000, base_amount 0, qty 0, movement date 2026-03-31. `date` is the movement date; the other
    values are the dimensions and resources (`department`, `business_line`, `production_order` stay empty).
    """
    from datetime import timedelta

    from frappe.beeone.registers.posting import Moment
    from frappe.utils import get_datetime, getdate

    from beeone_app.tests.factories.company import make_organization
    from beeone_app.tests.factories.inventory import put_record

    data = dict(values)
    day = getdate(data.pop("date", "2026-03-31"))
    if "organization" not in data:
        data["organization"] = make_organization().name
    if "employee" not in data:
        data["employee"] = make_employee(organization=data["organization"]).name
    if "earning_kind" not in data:
        data["earning_kind"] = make_earning_deduction_kind().name
    data.setdefault("pay_period", "2026-03-01")
    data.setdefault("record_kind", "accrued")
    data.setdefault("amount", 1000)
    data.setdefault("base_amount", 0)
    data.setdefault("qty", 0)
    moment = Moment(day, timedelta(0), get_datetime(day), "")
    return put_record("Payroll Register", "receipt", moment=moment, **data)


def make_vacation_reserve_inventory(**values):
    """A draft Vacation Reserve Inventory (ZAR-096). Defaults: a new organization, 31 December 2026, ssc_rate 22, no rows."""
    import frappe

    from beeone_app.tests.factories.company import make_organization

    data = dict(values)
    if "organization" not in data:
        data["organization"] = make_organization().name
    data.setdefault("posting_date", "2026-12-31")
    data.setdefault("ssc_rate", 22)
    data.setdefault("reflect_in_ledger", 1)
    doc = frappe.get_doc({"doctype": "Vacation Reserve Inventory", **data})
    doc.insert(ignore_permissions=True)
    return doc


def make_working_employee(hire="2026-01-01", **values):
    """Create an Employee hired on ``hire`` with its working record in Employee History.

    The rows of an accrual take only the employees working in its month (ZAR-049).
    """
    employee = make_employee(hire_date=hire, **values)
    make_employee_history(employee=employee.name, period=hire, is_working=1,
                          employment_type=employee.employment_type)
    return employee
