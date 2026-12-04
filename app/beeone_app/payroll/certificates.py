# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Certificates issued to the employees (T-2593): the income by months and the certificate of employment.

Source: docs/зарплата/довідки-працівникам.md. The income comes from the register «Нарахування і утримання» by the
month of accrual; position, department and hire date from the HR records on the certificate date; the signatures
from the responsible persons of the organization on the certificate date. Always Ukrainian (a document for outside
bodies): the texts here and in the templates are not translated.
"""

import frappe
from frappe import _
from frappe.utils import add_months, flt, formatdate, get_first_day, getdate, nowdate

from beeone_app.company.doctype.currency.currency_words import amount_in_words_uk
from beeone_app.company.responsible import get_responsible
from beeone_app.payroll.employee_history import history

DOCTYPE = "Employee Certificate"
INCOME_FORMAT = "Employee Income Certificate"
EMPLOYMENT_FORMAT = "Employee Employment Certificate"
FORMATS = {"income": INCOME_FORMAT, "employment": EMPLOYMENT_FORMAT}
KIND_LABELS = {"income": "Довідка про доходи", "employment": "Довідка з місця роботи"}
VIEW_SALARY_RIGHT = "Бачити зарплату"
MAX_MONTHS = 24
VARIANT_MONTHS = {"subsidy_6": 6, "subsidy_12": 12, "bank": 6, "other": 6}
PURPOSES = {
    "subsidy_6": "для пред'явлення до органу соціального захисту населення (призначення субсидії)",
    "subsidy_12": "для пред'явлення до органу соціального захисту населення (призначення субсидії)",
    "bank": "для пред'явлення до банку",
    "other": "для пред'явлення за місцем вимоги",
}
MONTHS = ("січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень", "жовтень",
          "листопад", "грудень")
EMPLOYMENT_TYPES = {"main": "за основним місцем роботи", "part_time": "за сумісництвом",
                    "civil_contract": "за цивільно-правовим договором"}
TAX_METHODS = ("pit", "military_levy")  # withholdings shown in columns of their own


def _date(value):
    return formatdate(value, "dd.mm.yyyy") if value else ""


def _money(value):
    return f"{flt(value):,.2f}".replace(",", " ").replace(".", ",")


def months_between(period_from, period_to):
    first, last = get_first_day(getdate(period_from)), get_first_day(getdate(period_to))
    months = []
    while first <= last:
        months.append(first)
        first = add_months(first, 1)
    return months


def default_period(variant, certificate_date=None):
    """Full months before the month of the certificate date: 12 for subsidy_12, else 6."""
    month = get_first_day(getdate(certificate_date or nowdate()))
    count = VARIANT_MONTHS.get(variant or "other", 6)
    return add_months(month, -count), add_months(month, -1)


def income_rows(organization, employee, period_from, period_to):
    """One row a month of the period (zero months too) from the register «Нарахування і утримання»."""
    months = months_between(period_from, period_to)
    rows = {m: {"month": m, "accrued": 0.0, "pit": 0.0, "military_levy": 0.0, "other_withheld": 0.0} for m in months}
    if months:
        records = frappe.db.sql(
            """select r.pay_period, r.record_kind, k.calc_method, sum(r.amount) as amount
            from `tabPayroll Register` r left join `tabEarning Deduction Kind` k on k.name = r.earning_kind
            where r.organization = %(organization)s and r.employee = %(employee)s
              and r.pay_period between %(first)s and %(last)s and r.record_kind in ('accrued', 'withheld')
            group by r.pay_period, r.record_kind, k.calc_method""",
            {"organization": organization, "employee": employee, "first": months[0], "last": months[-1]},
            as_dict=True,
        )
        for record in records:
            row = rows.get(get_first_day(getdate(record.pay_period)))
            if row is None:
                continue
            if record.record_kind == "accrued":
                column = "accrued"
            else:
                column = record.calc_method if record.calc_method in TAX_METHODS else "other_withheld"
            row[column] += flt(record.amount)
    result = []
    for month in months:
        row = {key: flt(value, 2) if key != "month" else value for key, value in rows[month].items()}
        row["net"] = flt(row["accrued"] - row["pit"] - row["military_levy"] - row["other_withheld"], 2)
        result.append(row)
    return result


def income_totals(rows):
    keys = ("accrued", "pit", "military_levy", "other_withheld", "net")
    return {key: flt(sum(row[key] for row in rows), 2) for key in keys}


def employment_state(employee, on_date):
    """Position, department, employment type, hire and dismissal dates on the date from the HR records.

    The hire date is the start of the continuous working period in force on the date (for a dismissed employee —
    of the last one before the dismissal)."""
    on_date = getdate(on_date)
    rows = [r for r in history(employee) if getdate(r["period"]) <= on_date]
    if not rows:
        title = frappe.db.get_value("Employee", employee, "title") or employee
        frappe.throw(_("Співробітник „{0}“ на {1} не прийнятий на роботу").format(title, _date(on_date)))
    dismissal = None
    if not rows[-1]["is_working"]:
        dismissal = rows[-1]["period"]
        while rows and not rows[-1]["is_working"]:
            rows.pop()
        if not rows:
            frappe.throw(_("Немає запису про прийняття на роботу"))
    last = rows[-1]
    hire = last["period"]
    for row in reversed(rows):
        if not row["is_working"]:
            break
        hire = row["period"]
    return {
        "is_working": dismissal is None,
        "position": last["position"],
        "department": last["department"],
        "employment_type": last["employment_type"],
        "hire_date": hire,
        "dismissal_date": dismissal,
    }


def can_view_salary(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or VIEW_SALARY_RIGHT in frappe.get_roles(user)


def _organization(organization):
    org = frappe.db.get_value(
        "Organization", organization,
        ["full_name", "title", "edrpou", "rnokpp", "legal_entity_kind", "legal_address", "phone"], as_dict=True,
    ) or {}
    fop = org.get("legal_entity_kind") == "individual_entrepreneur"
    return {
        "name": org.get("full_name") or org.get("title") or organization,
        "code_label": "РНОКПП" if fop else "Код ЄДРПОУ",
        "code": (org.get("rnokpp") if fop else org.get("edrpou")) or "",
        "address": org.get("legal_address") or "",
        "phone": org.get("phone") or "",
    }


def _signer(organization, kind, on_date, default_position):
    found = get_responsible(organization, kind, on_date) or {}
    return {"name": found.get("person_name") or "", "short": found.get("short") or "",
            "position": found.get("position_name") or default_position}


def _person(employee):
    values = frappe.db.get_value("Employee", employee, ["individual", "title", "employee_number"], as_dict=True) or {}
    individual = frappe.db.get_value(
        "Individual", values.get("individual"), ["full_name", "tax_id", "gender"], as_dict=True) or {}
    female = individual.get("gender") == "female"
    return {
        "full_name": individual.get("full_name") or values.get("title") or employee,
        "tax_id": individual.get("tax_id") or "",
        "employee_number": values.get("employee_number") or "",
        "pronoun": "вона" if female else "він",
        "works": "працює",
        "worked": "працювала" if female else "працював",
    }


def _title(doctype, name):
    return (frappe.db.get_value(doctype, name, "title") if name else None) or ""


def _common(doc, kind):
    if doc.certificate_kind != kind:
        frappe.throw(f"Ця форма друкується лише для довідки виду „{KIND_LABELS[kind]}“")
    state = employment_state(doc.employee, doc.certificate_date)
    return {
        "number": doc.number,
        "date": _date(doc.certificate_date),
        "organization": _organization(doc.organization),
        "person": _person(doc.employee),
        "position": _title("Position", state["position"]),
        "department": _title("Business Unit", state["department"]),
        "employment_type": EMPLOYMENT_TYPES.get(state["employment_type"], ""),
        "hire_date": _date(state["hire_date"]),
        "dismissal_date": _date(state["dismissal_date"]),
        "is_working": state["is_working"],
        "purpose": doc.purpose or PURPOSES["other"],
        "head": _signer(doc.organization, "head", doc.certificate_date, "Керівник"),
        "chief_accountant": _signer(doc.organization, "chief_accountant", doc.certificate_date, "Головний бухгалтер"),
    }


def employee_income_certificate_context(doc):
    """Jinja method (hooks.py `jinja`): the income certificate."""
    if not can_view_salary():
        frappe.throw("Немає права «Бачити зарплату»", frappe.PermissionError)
    context = _common(doc, "income")
    rows = income_rows(doc.organization, doc.employee, doc.period_from, doc.period_to)
    totals = income_totals(rows)
    count = len(rows) or 1
    context.update({
        "period_from": f"{MONTHS[getdate(doc.period_from).month - 1]} {getdate(doc.period_from).year}",
        "period_to": f"{MONTHS[getdate(doc.period_to).month - 1]} {getdate(doc.period_to).year}",
        "rows": [{"month": f"{MONTHS[r['month'].month - 1]} {r['month'].year}",
                  **{key: _money(r[key]) for key in ("accrued", "pit", "military_levy", "other_withheld", "net")}}
                 for r in rows],
        "totals": {key: _money(value) for key, value in totals.items()},
        "accrued_in_words": amount_in_words_uk(totals["accrued"], "UAH"),
        "is_bank": doc.variant == "bank",
        "average_accrued": _money(flt(totals["accrued"] / count, 2)),
        "average_net": _money(flt(totals["net"] / count, 2)),
    })
    return context


def employee_employment_certificate_context(doc):
    """Jinja method (hooks.py `jinja`): the certificate of employment."""
    from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import can_see_rates
    from beeone_app.payroll.planned import current_salary

    context = _common(doc, "employment")
    salary = None
    if doc.show_salary and can_see_rates():
        salary = _money(current_salary(doc.employee, getdate(doc.certificate_date)))
    context["salary"] = salary
    return context


@frappe.whitelist()
def issue_certificate(employee, certificate_kind, certificate_date=None, variant=None, period_from=None,
                      period_to=None, show_salary=0, purpose=None):
    """Record the certificate in the journal with a new number; returns its name and the print format."""
    frappe.has_permission("Employee", "read", employee, throw=True)
    frappe.has_permission(DOCTYPE, "create", throw=True)
    if certificate_kind == "income" and not can_view_salary():
        frappe.throw(_("Немає права «Бачити зарплату»"), frappe.PermissionError)
    doc = frappe.get_doc({
        "doctype": DOCTYPE,
        "employee": employee,
        "certificate_kind": certificate_kind,
        "certificate_date": certificate_date or nowdate(),
        "variant": variant,
        "period_from": period_from,
        "period_to": period_to,
        "show_salary": int(show_salary or 0),
        "purpose": purpose,
    }).insert()
    return {"name": doc.name, "number": doc.number, "print_format": FORMATS[doc.certificate_kind]}


@frappe.whitelist()
def period_for(variant, certificate_date=None):
    """The default period of the variant (the dialog of the employee form)."""
    first, last = default_period(variant, certificate_date)
    return {"period_from": str(first), "period_to": str(last), "purpose": PURPOSES.get(variant) or PURPOSES["other"]}
