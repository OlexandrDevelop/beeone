# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print forms of Payroll Accrual: «Розрахункова відомість» and «Зведення по видах» (ZAR-074).

Source of truth: docs/зарплата/нарахування-зарплати.md, "Друковані форми".
Always Ukrainian (the layout follows the optional form Т-51): the texts here and in the templates do not
depend on the user's language and are not translated. Printing needs the right «Бачити зарплату».
"""

import frappe
from frappe.utils import flt, formatdate

from beeone_app.company.doctype.currency.currency_words import amount_in_words_uk
from beeone_app.company.responsible import get_responsible

VIEW_RIGHT = "Бачити зарплату"
DASH = "—"


def _check_right():
    user = frappe.session.user
    if user != "Administrator" and VIEW_RIGHT not in frappe.get_roles(user):
        frappe.throw("Немає права «Бачити зарплату»", frappe.PermissionError)


def _money(value):
    return f"{flt(value):,.2f}".replace(",", "\u00a0").replace(".", ",")


def _signer(doc, kind):
    found = get_responsible(doc.organization, kind, doc.posting_date) or {}
    return {"name": found.get("person_name") or "", "position": found.get("position_name") or ""}


def _header(doc):
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou"], as_dict=True) or {}
    department = frappe.db.get_value("Business Unit", doc.department, "title") if doc.get("department") else ""
    return {
        "organization": org.get("full_name") or org.get("title") or doc.organization,
        "edrpou": org.get("edrpou") or "",
        "number": doc.get("number") or doc.name,
        "date": formatdate(doc.posting_date, "dd.mm.yyyy") if doc.posting_date else "",
        "period": formatdate(doc.pay_period, "MM.yyyy") if doc.pay_period else "",
        "department": department or "",
        "head": _signer(doc, "head"),
        "chief_accountant": _signer(doc, "chief_accountant"),
    }


def _employee(name):
    values = frappe.db.get_value("Employee", name, ["employee_number", "title", "individual"], as_dict=True) or {}
    full_name = frappe.db.get_value("Individual", values.get("individual"), "full_name") if values.get("individual") else None
    return {"name": full_name or values.get("title") or name, "number": values.get("employee_number") or ""}


def payroll_sheet_context(doc):
    """Jinja method (hooks.py `jinja`): header, one row per employee of `employee_totals`, totals, signatures."""
    _check_right()
    rows = []
    for row in doc.employee_totals:
        employee = _employee(row.employee)
        rows.append({
            "employee_name": employee["name"],
            "employee_number": employee["number"],
            "accrued": _money(row.accrued),
            "withheld": _money(row.withheld),
            "net_pay": _money(row.net_pay),
        })
    accrued = sum(flt(r.accrued) for r in doc.employee_totals)
    withheld = sum(flt(r.withheld) for r in doc.employee_totals)
    net = sum(flt(r.net_pay) for r in doc.employee_totals)
    return {
        **_header(doc),
        "rows": rows,
        "total_accrued": _money(accrued),
        "total_withheld": _money(withheld),
        "total_net": _money(net),
        "net_in_words": amount_in_words_uk(net, "UAH"),
    }


def _by_kind(rows):
    sums = {}
    for row in rows:
        sums[row.earning_kind] = sums.get(row.earning_kind, 0) + flt(row.amount)
    result = []
    for kind, amount in sums.items():
        title = frappe.db.get_value("Earning Deduction Kind", kind, "title") or kind
        result.append({"kind": title, "amount": amount})
    return sorted(result, key=lambda r: r["kind"])


def _block(rows):
    items = _by_kind(rows)
    return {
        "rows": [{"kind": i["kind"], "amount": _money(i["amount"])} for i in items],
        "total": _money(sum(i["amount"] for i in items)),
    }


def payroll_summary_context(doc):
    """Jinja method: accruals and deductions by kind, ESV as a separate block, totals."""
    _check_right()
    accrued = sum(flt(r.accrued) for r in doc.employee_totals)
    withheld = sum(flt(r.withheld) for r in doc.employee_totals)
    ssc = sum(flt(r.ssc) for r in doc.employee_totals)
    return {
        **_header(doc),
        "accruals": _block(doc.accruals),
        "deductions": _block(doc.deductions),
        "contributions": _block(doc.contributions),
        "total_accrued": _money(accrued),
        "total_withheld": _money(withheld),
        "total_net": _money(accrued - withheld),
        "total_ssc": _money(ssc),
    }
