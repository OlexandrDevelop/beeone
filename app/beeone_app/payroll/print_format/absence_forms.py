# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print forms of Vacation and Sick Leave (T-2559): the vacation order П-3 and the calculation of the average pay.

Source of truth: docs/зарплата/відпустка.md and лікарняний.md, «Друковані форми». Always Ukrainian (regulated forms).
"""

import frappe
from frappe.utils import getdate

from beeone_app.payroll.print_format.hr_orders import ORDER_SUFFIX, _date, _money, _position, _signer, _title

VACATION_KINDS = {
    "annual_main": "щорічна основна відпустка",
    "annual_additional": "щорічна додаткова відпустка",
    "study": "навчальна відпустка",
    "unpaid": "відпустка без збереження заробітної плати",
    "unpaid_statutory": "відпустка без збереження заробітної плати (ст. 25 Закону України «Про відпустки»)",
    "maternity": "відпустка у зв'язку з вагітністю та пологами",
    "childcare": "відпустка для догляду за дитиною до досягнення нею трирічного віку",
}
SICK_KINDS = {
    "illness": "захворювання",
    "injury": "травма, не пов'язана з виробництвом",
    "work_injury": "нещасний випадок на виробництві",
    "child_care": "догляд за хворою дитиною",
    "family_care": "догляд за хворим членом сім'ї",
    "quarantine": "карантин",
    "maternity": "вагітність і пологи",
}
MONTHS = ("січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень", "жовтень",
          "листопад", "грудень")


def _month(value):
    value = getdate(value)
    return f"{MONTHS[value.month - 1]} {value.year}"


def _common(doc):
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou"], as_dict=True) or {}
    employee = frappe.db.get_value("Employee", doc.employee, ["employee_number", "title", "individual", "department", "position"], as_dict=True) or {}
    return {
        "organization": org.get("full_name") or org.get("title") or doc.organization,
        "edrpou": org.get("edrpou") or "",
        "date": _date(doc.posting_date),
        "employee_name": _title("Individual", employee.get("individual"), "full_name") or employee.get("title") or doc.employee,
        "employee_number": employee.get("employee_number") or "",
        "department": _title("Business Unit", employee.get("department")),
        "position": _position(employee.get("position")).get("title") or "",
        "date_from": _date(doc.date_from),
        "date_to": _date(doc.date_to),
        "days": doc.days or 0,
        "head": _signer(doc.organization, "head", doc.posting_date),
        "chief_accountant": _signer(doc.organization, "chief_accountant", doc.posting_date),
    }


def vacation_order_context(doc):
    """Jinja method (hooks.py `jinja`): the order П-3."""
    return {**_common(doc), "number": f"{doc.get('number') or doc.name}{ORDER_SUFFIX}", "kind": VACATION_KINDS.get(doc.vacation_kind, "")}


def average_earnings_context(doc):
    """Jinja method: the calculation of the average pay of a vacation or a sick leave."""
    sick = doc.doctype == "Sick Leave"
    titles = dict(frappe.get_all("Earning Deduction Kind", fields=["name", "title"], as_list=True))
    return {
        **_common(doc),
        "number": doc.get("number") or doc.name,
        "title": "Розрахунок допомоги з тимчасової непрацездатності" if sick else "Розрахунок відпускних",
        "basis": "Порядок, затверджений постановою КМУ від 26.09.2001 № 1266" if sick
        else "Порядок, затверджений постановою КМУ від 08.02.1995 № 100",
        "kind": SICK_KINDS.get(doc.sick_kind, "") if sick else VACATION_KINDS.get(doc.vacation_kind, ""),
        "sick": sick,
        "certificate": doc.get("certificate_number") or "",
        "period": f"{_date(doc.period_from)} – {_date(doc.period_to)}" if doc.period_from else "",
        "months": [
            {"month": _month(r.month), "earnings": _money(r.earnings), "days": r.days or 0, "counted": _money(r.counted),
             "note": ("введено вручну" if r.is_manual else (r.note or ""))}
            for r in doc.earnings
        ],
        "total_earnings": _money(doc.total_earnings),
        "total_days": doc.total_days or 0,
        "average_daily": _money(doc.average_daily),
        "percent": f"{doc.get('percent') or 0:g}",
        "insurance_years": f"{doc.get('insurance_years') or 0:g}",
        "employer_days": doc.get("employer_days") or 0,
        "employer_amount": _money(doc.get("employer_amount")),
        "fund_days": doc.get("fund_days") or 0,
        "fund_amount": _money(doc.get("fund_amount")),
        "amount": _money(doc.amount),
        "distribution": [
            {"month": _month(r.month), "kind": titles.get(r.earning_kind) or r.earning_kind, "days": r.days or 0, "amount": _money(r.amount)}
            for r in doc.distribution
        ],
    }


def vacation_schedule_context(doc):
    """Jinja method: the print of «Графік відпусток» (T-2560, графік-відпусток.md)."""
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou"], as_dict=True) or {}
    rows = []
    for row in sorted(doc.rows, key=lambda r: (str(r.date_from or "9999"), r.idx)):
        emp = frappe.db.get_value("Employee", row.employee, ["employee_number", "title", "individual", "department", "position"], as_dict=True) or {}
        rows.append({
            "name": _title("Individual", emp.get("individual"), "full_name") or emp.get("title") or row.employee,
            "number": emp.get("employee_number") or "",
            "position": _position(emp.get("position")).get("title") or "",
            "department": _title("Business Unit", emp.get("department")),
            "days": row.days or "",
            "date_from": _date(row.date_from),
            "date_to": _date(row.date_to),
            "note": row.note or "",
        })
    on = doc.posting_date
    return {
        "organization": org.get("full_name") or org.get("title") or doc.organization,
        "edrpou": org.get("edrpou") or "",
        "year": doc.year,
        "number": doc.get("number") or doc.name,
        "date": _date(on),
        "rows": rows,
        "head": _signer(doc.organization, "head", on),
        "chief_accountant": _signer(doc.organization, "chief_accountant", on),
    }


def business_trip_order_context(doc):
    """Jinja method: the order of the business trip (T-2561, відрядження.md)."""
    return {
        **_common(doc),
        "number": f"{doc.get('number') or doc.name}{ORDER_SUFFIX}",
        "destination": doc.destination or "",
        "purpose": doc.purpose or "",
        "funding": doc.funding_source or "",
        "allowance": _money(doc.daily_allowance),
    }



def pfu_claim_context(doc):
    """Jinja method: «Заява-розрахунок» to the Pension Fund of a sick leave (T-2576, лікарняний.md, «Заява-розрахунок ПФУ»);
    the accountant enters the claim on the PFU portal by the print."""
    common = _common(doc)
    individual = frappe.db.get_value("Employee", doc.employee, "individual")
    return {
        **common,
        "number": doc.get("number") or doc.name,
        "certificate": doc.certificate_number or "",
        "tax_id": (frappe.db.get_value("Individual", individual, "tax_id") if individual else None) or "",
        "kind": SICK_KINDS.get(doc.sick_kind, ""),
        "insurance_years": f"{doc.insurance_years or 0:g}",
        "percent": f"{doc.percent or 0:g}",
        "period_from": _date(doc.period_from),
        "period_to": _date(doc.period_to),
        "total_earnings": _money(doc.total_earnings),
        "total_days": doc.total_days or 0,
        "average_daily": _money(doc.average_daily),
        "fund_days": doc.fund_days or 0,
        "fund_amount": _money(doc.fund_amount),
    }
