"""Script Report «Payslip» (ZAR-087): skeleton with parameters, variants and rights.

Source: docs/зарплата/звіт-розрахунковий-листок.md. Parameter behaviour (ZAR-088) lives here too; the data is
ZAR-089 (payslip_data.py), the layout and print ZAR-090.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import add_months, get_first_day, get_last_day, getdate, nowdate

from beeone_app.payroll.employee_history import state_on
from beeone_app.payroll.report.payslip.payslip_data import get_payslip

REPORT = "Payslip"
REPORT_ROLES = ("Кадровик", "Бухгалтер")
SELF_ROLE = "Співробітник"
ACCRUAL = "Payroll Accrual"
PAYOUT_DOCTYPES = ("Cash Payment", "Bank Payment")
VIEW_SALARY_RIGHT = "Бачити зарплату"

EMPLOYEE_SHEET = "Листок співробітника"
UNIT_SHEETS = "Листки підрозділу"
EMPLOYEE_LIMIT = 500
SELF_SERVICE = "Листок для співробітника (самообслуговування)"
VARIANTS = (EMPLOYEE_SHEET, UNIT_SHEETS, SELF_SERVICE)
DEFAULT_VARIANT = EMPLOYEE_SHEET

# The grouping is fixed: the user cannot change it. Sections of a sheet, in order.
SECTIONS = ("accrued", "withheld", "employer_contribution", "settlements")
SECTION_LABELS = {
    "accrued": "Нараховано",
    "withheld": "Утримано",
    "employer_contribution": "Внески роботодавця",
    "settlements": "Розрахунки",
}
GROUPING = {name: list(SECTIONS) for name in VARIANTS}
# a variant presets the parameters; the self-service sheet never shows employer contributions
VARIANT_PRESETS = {
    EMPLOYEE_SHEET: {},
    UNIT_SHEETS: {"employee": None},
    SELF_SERVICE: {"show_contributions": 0},
}

FILTERS = [
    {"fieldname": "pay_period", "label": "Pay Period", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization", "reqd": 1},
    {"fieldname": "employee", "label": "Employee", "fieldtype": "Link", "options": "Employee"},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit"},
    {"fieldname": "show_contributions", "label": "Show Employer Contributions", "fieldtype": "Check", "default": "0"},
    {
        "fieldname": "variant",
        "label": "Report Variant",
        "fieldtype": "Select",
        "options": "\n" + "\n".join(VARIANTS),
    },
]


def get_filters():
    return deepcopy(FILTERS)


def default_pay_period(today=None):
    """First day of the previous month."""
    return str(get_first_day(add_months(getdate(today or nowdate()), -1)))


def default_organization():
    """The main organization of the user (User Default), else the default organization setting."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import get_setting

    return get_setting("default_organization")


def get_default_filters(today=None):
    return {"pay_period": default_pay_period(today), "organization": default_organization(), "show_contributions": 0}


def can_view_salary(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or VIEW_SALARY_RIGHT in frappe.get_roles(user)


def is_self_service(user=None):
    """A user with only the role «Співробітник» (no HR / accounting role) sees the own sheet only."""
    user = user or frappe.session.user
    if user == "Administrator":
        return False
    roles = set(frappe.get_roles(user))
    return SELF_ROLE in roles and not roles & set(REPORT_ROLES)


def available_variants(user=None):
    return [SELF_SERVICE] if is_self_service(user) else list(VARIANTS)


def apply_variant(filters, user=None):
    """Preset `filters` by the variant; the self-service role is always held to its own variant."""
    filters = frappe._dict(filters or {})
    variant = filters.get("variant") or DEFAULT_VARIANT
    if variant not in VARIANTS:
        frappe.throw(_("Невідомий варіант звіту: {0}").format(variant))
    if is_self_service(user):
        variant = SELF_SERVICE
    filters.variant = variant
    filters.update(VARIANT_PRESETS[variant])
    filters.group_by = list(GROUPING[variant])
    if not can_view_salary(user):
        filters.show_contributions = 0
    return filters


def check_access(user=None):
    user = user or frappe.session.user
    if user == "Administrator":
        return
    if not set(frappe.get_roles(user)) & set(REPORT_ROLES + (SELF_ROLE,)):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def month_start(value=None):
    return get_first_day(getdate(value or nowdate()))


def own_employee(user=None, organization=None):
    """The Employee linked to the user (optionally in the organization), or None."""
    filters = {"user": user or frappe.session.user, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    return frappe.db.get_value("Employee", filters, "name")


def employees_with_records(organization, pay_period, department=None):
    """Employees of the organization with a record in the accruals or settlements register for the
    month; with `department` only those who work in it at the month end."""
    period = month_start(pay_period)
    names = set()
    for doctype in ("Payroll Register", "Payroll Settlements"):
        names.update(
            frappe.get_all(
                doctype,
                filters={"organization": organization, "pay_period": period},
                pluck="employee",
                ignore_permissions=True,
            )
        )
    if department:
        end = get_last_day(period)
        names = {
            name
            for name in names
            if (state := state_on(name, end)) and state["is_working"] and state["department"] == department
        }
    return sorted(names)


def normalize_filters(filters, user=None):
    """Bring the parameters to one consistent state: the month to its first day (not later than the
    current month), the dependent `employee` / `department` cleared when they do not belong, the
    self-service role held to its own employee and without employer contributions."""
    user = user or frappe.session.user
    filters = apply_variant(filters, user)
    filters.pay_period = str(month_start(filters.get("pay_period") or default_pay_period()))
    if getdate(filters.pay_period) > month_start():
        frappe.throw(_("Місяць не може бути пізніше за поточний"))
    organization = filters.get("organization") or default_organization()
    filters.organization = organization
    if organization and user != "Administrator" and not frappe.has_permission("Organization", "read", organization, user=user):
        frappe.throw(_("Not permitted"), frappe.PermissionError)

    if filters.get("department"):
        if frappe.db.get_value("Business Unit", filters.department, "unit_type") != "department":
            filters.department = None
    if is_self_service(user):
        own = own_employee(user, organization)
        if not own:
            frappe.throw(_("Користувача не пов'язано зі співробітником організації"), frappe.PermissionError)
        if filters.get("employee") and filters.employee != own:
            frappe.throw(_("Not permitted"), frappe.PermissionError)
        filters.employee = own
        filters.show_contributions = 0
        return filters

    employee = filters.get("employee")
    if employee:
        allowed = employees_with_records(organization, filters.pay_period, filters.get("department"))
        if employee not in allowed:
            org = frappe.db.get_value("Employee", employee, "organization")
            if org != organization or filters.get("department"):
                # foreign organization or not in the department at the month end
                filters.employee = None
    return filters


def check_selection(filters):
    """The employees of the run: the chosen one, else every employee with records for the month."""
    if filters.get("variant") == UNIT_SHEETS and not filters.get("department"):
        frappe.throw(_("Вкажіть підрозділ"))
    if filters.get("employee"):
        return [filters.employee]
    employees = employees_with_records(filters.organization, filters.pay_period, filters.get("department"))
    if len(employees) > EMPLOYEE_LIMIT:
        frappe.throw(_("Уточніть відбір: понад {0} співробітників").format(EMPLOYEE_LIMIT))
    return employees


@frappe.whitelist()
def employee_query(doctype, txt, searchfield, start, page_len, filters):
    """@choice for `employee`: employees of the organization with records for the month (and in the
    department at the month end); the self-service role gets only the own one."""
    filters = frappe._dict(frappe.parse_json(filters) if isinstance(filters, str) else filters or {})
    organization = filters.get("organization") or default_organization()
    if is_self_service():
        names = [n for n in [own_employee(organization=organization)] if n]
    else:
        names = employees_with_records(
            organization, filters.get("pay_period") or default_pay_period(), filters.get("department")
        )
    if not names:
        return []
    return frappe.get_all(
        "Employee",
        filters={"name": ["in", names]},
        # the link check asks with the stored value (the name), the user types a part of the title
        or_filters={"title": ["like", f"%{txt}%"], "name": ["like", f"%{txt}%"]},
        fields=["name", "title"],
        order_by="title",
        limit_start=start,
        limit_page_length=page_len,
        as_list=True,
        ignore_permissions=True,
    )


@frappe.whitelist()
def params_state(filters=None):
    """Consistent parameters for the form: dependent fields cleared, self-service forced values."""
    filters = frappe.parse_json(filters) if isinstance(filters, str) else filters
    filters = normalize_filters(filters)
    return {
        "pay_period": filters.pay_period,
        "organization": filters.organization,
        "employee": filters.get("employee"),
        "department": filters.get("department"),
        "show_contributions": filters.get("show_contributions") or 0,
        "employee_locked": is_self_service(),
        "show_contributions_enabled": can_view_salary() and not is_self_service(),
    }


def get_columns():
    return [
        {"fieldname": "earning_kind", "label": "Kind", "fieldtype": "Link", "options": "Earning Deduction Kind", "width": 220},
        {"fieldname": "qty", "label": "Quantity", "fieldtype": "Float", "precision": 3, "width": 100},
        {"fieldname": "base_amount", "label": "Base", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "amount", "label": "Amount", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "balance_open", "label": "Opening Debt", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "net_accrued", "label": "Net Accrued", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "paid", "label": "Paid", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "deposited", "label": "Deposited Wages", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "deposit_balance", "label": "Deposit Balance", "fieldtype": "Currency", "precision": 2, "width": 120},
        {"fieldname": "balance_close", "label": "Closing Debt", "fieldtype": "Currency", "precision": 2, "width": 120},
    ]


def sheet_rows(sheet, labels=SECTION_LABELS):
    """Flat rows of one sheet: a total row per section followed by its kind rows, then the settlements row.
    Zero rows and empty sections are left out; each row carries `tones` (negative → red) and `drill`."""
    employee = sheet["header"]["employee"]
    rows = []
    for kind in SECTIONS[:-1]:
        section = sheet["sections"][kind]
        if not section["rows"]:
            continue
        rows.append(
            {
                "employee": employee,
                "section": kind,
                "earning_kind": _(labels[kind]),
                "amount": section["total"],
                "indent": 0,
                "bold": 1,
                "drill": {"employee": employee, "section": kind},
            }
        )
        for row in section["rows"]:
            rows.append(
                {
                    "employee": employee,
                    "section": kind,
                    "earning_kind": row["earning_kind"],
                    "qty": row["qty"],
                    "base_amount": row["base_amount"],
                    "amount": row["amount"],
                    "indent": 1,
                    "drill": {"employee": employee, "section": kind, "earning_kind": row["earning_kind"]},
                }
            )
    rows.append(
        {"employee": employee, "section": "settlements", "earning_kind": _(labels["settlements"]), "indent": 0, "bold": 1,
         "drill": {"employee": employee, "section": "settlements"}}
        | {key: sheet["settlements"][key] for key in ("balance_open", "net_accrued", "paid", "deposited", "deposit_balance", "balance_close", "overpaid")}
    )
    for row in rows:
        row["tones"] = row_tones(row)
    return rows


def row_tones(row):
    """{fieldname: "negative"}: a negative debt (overpayment) and any negative sum is shown red."""
    from frappe.beeone import report_tones

    fields = ("amount", "balance_open", "balance_close", "net_accrued")
    return {name: "negative" for name in fields if report_tones.is_negative(row.get(name))}


def _own_check(employee):
    """The self-service role may open its own sheet only."""
    if is_self_service() and employee != own_employee():
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def _filters(filters):
    return frappe._dict(frappe.parse_json(filters) if isinstance(filters, str) else filters or {})


@frappe.whitelist()
def drilldown(row=None, column=None, filters=None):
    """Route of a click on a sum: the Payroll Accrual documents that formed it (one → the document, several → a
    list); on «Виплачено» the payout documents (Cash Payment / Bank Payment) of the employee for the month."""
    check_access()
    row, filters = _filters(row), normalize_filters(_filters(filters))
    drill = row.get("drill") or {}
    employee = drill.get("employee") or row.get("employee")
    if not employee:
        return None
    _own_check(employee)
    period = filters.pay_period
    if column == "paid":
        return _payout_route(filters.organization, employee, period)
    if column not in ("amount", "net_accrued"):
        return None
    conditions = {"organization": filters.organization, "employee": employee, "pay_period": period, "registrar_type": ACCRUAL}
    if drill.get("earning_kind"):
        conditions["earning_kind"] = drill["earning_kind"]
    elif drill.get("section") in ("accrued", "withheld", "employer_contribution"):
        conditions["record_kind"] = drill["section"]
    elif column == "net_accrued":
        conditions["record_kind"] = ["in", ["accrued", "withheld"]]
    names = frappe.get_all("Payroll Register", filters=conditions, pluck="registrar", distinct=True, ignore_permissions=True)
    return _documents_route(ACCRUAL, names)


def _documents_route(doctype, names):
    names = sorted(set(names))
    if len(names) == 1:
        return ["Form", doctype, names[0]]
    return ["List", doctype, {"name": ["in", names or [""]]}]


def _payout_route(organization, employee, period):
    rows = frappe.get_all(
        "Payroll Settlements",
        filters={
            "organization": organization,
            "employee": employee,
            "direction": "expense",
            "registrar_type": ["in", list(PAYOUT_DOCTYPES)],
            "posting_date": ["between", [period, get_last_day(period)]],
        },
        fields=["registrar_type", "registrar"],
        ignore_permissions=True,
    )
    by_type = {}
    for r in rows:
        by_type.setdefault(r.registrar_type, set()).add(r.registrar)
    if len(by_type) == 1:
        doctype, names = next(iter(by_type.items()))
        return _documents_route(doctype, names)
    names = sorted({r.registrar for r in rows})
    # both kinds of money documents: the register records of the payouts list them together
    return ["List", "Payroll Settlements", {"registrar": ["in", names or [""]], "employee": employee}]


def _sheets(filters):
    filters = normalize_filters(_filters(filters))
    show = bool(int(filters.get("show_contributions") or 0))
    return filters, [get_payslip(filters.organization, e, filters.pay_period, show) for e in check_selection(filters)]


@frappe.whitelist()
def print_html(filters=None):
    """The sheets for print, a page each, in Ukrainian; the page size (A5 / A4) is set by `to_pdf`."""
    from beeone_app.payroll.report.payslip import payslip_print

    check_access()
    filters, sheets = _sheets(filters)
    return payslip_print.render_html(sheets, filters.organization, filters.pay_period)


@frappe.whitelist()
def export_pdf(filters=None, page_size="A5"):
    """PDF of the sheets (Ukrainian whatever the user language) to send to the employee."""
    from beeone_app.payroll.report.payslip import payslip_print

    check_access()
    filters, sheets = _sheets(filters)
    html = payslip_print.render_html(sheets, filters.organization, filters.pay_period)
    frappe.response["filename"] = f"payslip_{filters.pay_period}.pdf"
    frappe.response["filecontent"] = payslip_print.to_pdf(html, page_size)
    frappe.response["type"] = "pdf"


REPORT = "Payslip"


def get_report_structure(filters=None):
    """The tab «Структура» of the fixed form: a sheet per employee with its sections and the settlements row is the
    blank, so the only level is the line of the form (the order of the rows never changes); the resources are the
    base over the amount and the debt at the start over the one at the end, the net accrued over the paid. The
    printed sheets are not changed."""
    from beeone_app.ledger.report import structure

    return structure.form_structure(
        [
            ("amounts", "Amount", (("base_amount", "Base"), ("amount", "Amount"))),
            ("debt", "Debt", (("balance_open", "Opening Debt"), ("balance_close", "Closing Debt"))),
            ("settlement", "Settlements", (("net_accrued", "Net Accrued"), ("paid", "Paid"))),
        ]
    )


def execute(filters=None):
    """(columns, data): the sheets of the selected employees one after another; the resources «one under another»
    when the user chose so in the tab «Структура»."""
    from beeone_app.ledger.report import structure

    columns, data = _rows(filters)
    return structure.stacked(REPORT, columns, data, get_report_structure(filters))


def _rows(filters):
    check_access()
    filters = normalize_filters(filters)
    data = []
    for employee in check_selection(filters):
        sheet = get_payslip(filters.organization, employee, filters.pay_period, bool(int(filters.get("show_contributions") or 0)))
        data.extend(sheet_rows(sheet))
    return get_columns(), data
