# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print forms of T-2595: «Штатний розпис» and the personal card of the employee П-2.

Source of truth: docs/зарплата/штатний-розпис.md («Друковані форми»), фізичні-особи.md («Друковані форми»).
The card П-2 follows the typical form approved by the order of Держкомстат and Міноборони of 25.12.2009 No 495/656.
Always Ukrainian (regulated forms): the texts here and in the templates are not translated.
"""

import frappe
from dateutil.relativedelta import relativedelta
from frappe.utils import add_days, flt, getdate, nowdate

from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import can_see_rates
from beeone_app.payroll.print_format.absence_forms import VACATION_KINDS
from beeone_app.payroll.print_format.hr_orders import (
    DASH,
    EMPLOYMENT_TYPES,
    ORDER_SUFFIX,
    _date,
    _money,
    _position,
    _signer,
    _title,
)

MARITAL = {
    "single": ("неодружений", "незаміжня"),
    "married": ("одружений", "заміжня"),
    "divorced": ("розлучений", "розлучена"),
    "widowed": ("вдівець", "вдова"),
}
EDUCATION_LEVELS = {
    "basic_secondary": "базова середня", "complete_secondary": "профільна (повна загальна) середня",
    "vocational": "професійна (професійно-технічна)", "pre_higher": "фахова передвища",
    "junior_bachelor": "молодший бакалавр", "bachelor": "бакалавр", "master": "магістр",
    "phd": "доктор філософії", "doctor": "доктор наук",
}
STUDY_FORMS = {"full_time": "денна", "evening": "вечірня", "extramural": "заочна", "distance": "дистанційна"}
RELATIONS = {"husband": "чоловік", "wife": "дружина", "son": "син", "daughter": "донька", "father": "батько",
             "mother": "мати", "other": "інше"}
MILITARY_STATUS = {"liable": "військовозобов'язаний", "conscript": "призовник", "reservist": "резервіст",
                   "not_liable": "не перебуває на військовому обліку"}


def _units(value):
    value = flt(value, 2)
    return str(int(value)) if value == int(value) else f"{value:.2f}".rstrip("0").replace(".", ",")


def _organization(organization):
    org = frappe.db.get_value("Organization", organization, ["full_name", "title", "edrpou"], as_dict=True) or {}
    return org.get("full_name") or org.get("title") or organization, org.get("edrpou") or ""


# ---------------------------------------------------------------- «Штатний розпис»


def staffing_table_context(doc):
    """Jinja method (hooks.py `jinja`): the staffing table by departments with the subtotals."""
    see_rates = can_see_rates()
    organization, edrpou = _organization(doc.organization)
    groups: dict = {}
    for row in doc.rows:
        groups.setdefault(row.department or "", []).append(row)
    departments, number = [], 0
    for department in sorted(groups, key=lambda d: (d == "", _title("Business Unit", d))):
        rows = []
        for row in groups[department]:
            number += 1
            position = frappe.db.get_value("Position", row.position, ["title", "kp_code"], as_dict=True) or {}
            salary = _money(row.salary) if see_rates and flt(row.salary) else DASH
            if see_rates and flt(row.salary_max):
                salary = f"{_money(row.salary)} – {_money(row.salary_max)}"
            rows.append({
                "number": number,
                "position": position.get("title") or row.position,
                "kp_code": position.get("kp_code") or "",
                "units": _units(row.staff_units),
                "salary": salary,
                "fund": _money(row.monthly_fund) if see_rates else DASH,
            })
        units = sum(flt(r.staff_units) for r in groups[department])
        fund = sum(flt(r.monthly_fund) for r in groups[department])
        departments.append({
            "title": _title("Business Unit", department) if department else "Без підрозділу",
            "rows": rows,
            "units": _units(units),
            "fund": _money(fund) if see_rates else DASH,
        })
    effective = getdate(doc.effective_date)
    return {
        "organization": organization,
        "edrpou": edrpou,
        "number": doc.get("number") or doc.name,
        "date": _date(doc.posting_date),
        "year": effective.year,
        "effective_date": _date(effective),
        "approval_order": doc.approval_order or "",
        "departments": departments,
        "total_units": _units(doc.total_units),
        "total_fund": _money(doc.total_fund) if see_rates else DASH,
        "head": _signer(doc.organization, "head", doc.posting_date),
        "chief_accountant": _signer(doc.organization, "chief_accountant", doc.posting_date),
    }


# ---------------------------------------------------------------- the personal card П-2


def working_periods(rows, on_date):
    """(start, end) of the periods «працює» of the HR records up to the date; the dismissal day is a working day."""
    periods, start = [], None
    for row in rows:
        day = getdate(row["period"])
        if day > on_date:
            break
        if row["is_working"] and start is None:
            start = day
        elif not row["is_working"] and start is not None:
            periods.append((start, day))
            start = None
    if start is not None:
        periods.append((start, on_date))
    return periods


def add_experience(years, months, days, periods):
    """The experience before the hire plus the periods (calendar years, months, days; 30 days carry a month)."""
    for start, end in periods:
        delta = relativedelta(add_days(end, 1), start)
        years, months, days = years + delta.years, months + delta.months, days + delta.days
    months, days = months + days // 30, days % 30
    return years + months // 12, months % 12, days


def _hr_rows(employee, see_rates):
    from beeone_app.payroll.employee_history import history
    from beeone_app.payroll.planned import current_salary

    rows = history(employee)
    result = []
    for row in rows:
        position = frappe.db.get_value("Position", row["position"], ["title", "kp_code"], as_dict=True) or {}
        basis = frappe.db.get_value("Employee History", row["name"], "basis_document")
        reason = ""
        if not row["is_working"] and basis:
            reason = frappe.db.get_value("Hire Transfer Dismissal Employee",
                                         {"parent": basis, "employee": employee}, "dismissal_reason") or ""
        salary = DASH
        if see_rates and row["is_working"]:
            amount = current_salary(employee, getdate(row["period"]))
            salary = _money(amount) if amount else DASH
        result.append({
            "date": _date(row["period"]),
            "department": _title("Business Unit", row["department"]),
            "position": "Звільнено" + (f" ({reason})" if reason else "") if not row["is_working"]
            else position.get("title") or "",
            "kp_code": position.get("kp_code") or "" if row["is_working"] else "",
            "salary": salary,
            "basis": f"наказ № {basis}{ORDER_SUFFIX}" if basis else "",
            "is_working": row["is_working"],
            "reason": reason,
        })
    return rows, result


def _vacations(employee):
    rows = frappe.get_all(
        "Vacation", filters={"employee": employee, "docstatus": 1},
        fields=["name", "posting_date", "vacation_kind", "date_from", "date_to", "days", "period_from", "period_to"],
        order_by="date_from asc", ignore_permissions=True,
    )
    return [{
        "kind": VACATION_KINDS.get(r.vacation_kind, ""),
        "period": f"{_date(r.period_from)} – {_date(r.period_to)}" if r.period_from else "",
        "days": r.days or "",
        "date_from": _date(r.date_from),
        "date_to": _date(r.date_to),
        "basis": f"наказ № {r.name}{ORDER_SUFFIX} від {_date(r.posting_date)}",
    } for r in rows]


def employee_personal_card_context(doc):
    """Jinja method (hooks.py `jinja`): the personal card П-2 of the employee from the individual and the HR records on
    the print date (today)."""
    from beeone_app.counterparties.contact_info import get_contact_info

    today = getdate(nowdate())
    see_rates = can_see_rates()
    organization, edrpou = _organization(doc.organization)
    person = frappe.get_doc("Individual", doc.individual) if doc.individual else frappe._dict()
    female = person.get("gender") == "female"
    history_rows, hr_rows = _hr_rows(doc.name, see_rates)
    periods = working_periods(history_rows, today)
    total = add_experience(int(person.get("prior_experience_years") or 0), int(person.get("prior_experience_months") or 0),
                           int(person.get("prior_experience_days") or 0), periods)
    first_hire = next((r for r in history_rows if r["is_working"]), None)
    dismissed = bool(history_rows) and not history_rows[-1]["is_working"]
    passport = (person.get("documents") or [None])[0]
    actual = next((r.get("presentation") for r in get_contact_info("individual", doc.individual)
                   if r.get("kind") == "actual_address"), "") if doc.individual else ""
    return {
        "organization": organization,
        "edrpou": edrpou,
        "date": _date(today),
        "employee_number": doc.employee_number or "",
        "tax_id": person.get("tax_id") or "",
        "gender": "Ж" if female else "Ч",
        "work_kind": EMPLOYMENT_TYPES.get((first_hire or {}).get("employment_type") or doc.employment_type, ""),
        "last_name": person.get("last_name") or "",
        "first_name": person.get("first_name") or "",
        "middle_name": person.get("middle_name") or "",
        "birth_date": _date(person.get("birth_date")),
        "birth_place": person.get("birth_place") or "",
        "citizenship": person.get("citizenship") or "",
        "education": [{
            "level": EDUCATION_LEVELS.get(r.level, ""), "institution": r.institution or "", "diploma": r.diploma or "",
            "year": r.graduation_year or "", "specialty": r.specialty or "", "qualification": r.qualification or "",
            "form": STUDY_FORMS.get(r.study_form, ""),
        } for r in person.get("education") or []],
        "foreign_languages": person.get("foreign_languages") or "",
        "last_workplace": person.get("last_workplace") or "",
        "last_position": person.get("last_position") or "",
        "last_dismissal_date": _date(person.get("last_dismissal_date")),
        "last_dismissal_reason": person.get("last_dismissal_reason") or "",
        "experience": {"years": total[0], "months": total[1], "days": total[2]},
        "prior_experience": {"years": int(person.get("prior_experience_years") or 0),
                             "months": int(person.get("prior_experience_months") or 0),
                             "days": int(person.get("prior_experience_days") or 0)},
        "pension_info": person.get("pension_info") or "",
        "marital_status": MARITAL.get(person.get("marital_status"), ("", ""))[1 if female else 0],
        "family": [{"relation": RELATIONS.get(r.relation, ""), "full_name": r.full_name or "", "year": r.birth_year or ""}
                   for r in person.get("family") or []],
        "children": sum(1 for r in person.get("family") or [] if r.relation in ("son", "daughter")),
        "actual_address": actual or "",
        "registration_address": person.get("registration_address") or "",
        "passport": {
            "series": (passport.get("series") if passport else "") or "",
            "number": (passport.get("number") if passport else "") or "",
            "issued_by": (passport.get("issued_by") if passport else "") or "",
            "issued_date": _date(passport.get("issued_date")) if passport else "",
        },
        "military": {
            "status": MILITARY_STATUS.get(person.get("military_status"), ""),
            "rank": person.get("military_rank") or "",
            "specialty": person.get("military_specialty") or "",
            "category": person.get("military_category") or "",
            "document": person.get("military_document") or "",
            "tck": person.get("tck") or "",
            "reserved": "так" + (f", до {_date(person.get('reserved_until'))}" if person.get("reserved_until") else "")
            if person.get("is_reserved") else "",
        },
        "appointments": hr_rows,
        "vacations": _vacations(doc.name),
        "comment": person.get("comment") or "",
        "dismissal_date": _date(history_rows[-1]["period"]) if dismissed else "",
        "dismissal_reason": hr_rows[-1]["reason"] if dismissed else "",
        "full_name": person.get("full_name") or doc.title or doc.name,
    }
