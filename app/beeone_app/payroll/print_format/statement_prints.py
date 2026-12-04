# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Print forms of Payroll Statement: «Платіжна відомість» and «Список для банку» (ZAR-085).

Source of truth: docs/зарплата/платіжна-відомість.md, "Друковані форми".
Always Ukrainian (the layout follows the optional form Т-53): the texts here and in the templates do not
depend on the user's language and are not translated. Printing needs the right «Бачити зарплату»;
the РНОКПП column is filled only with the right «Персональні дані».
"""

import frappe
from frappe.utils import flt, formatdate

from beeone_app.company.doctype.currency.currency_words import amount_in_words_uk
from beeone_app.payroll.print_format.payroll_prints import _check_right, _employee, _header, _money

PERSONAL_DATA_RIGHT = "Персональні дані"
CARD = "card"
NOT_APPROVED = "Не затверджено"
BANK_ONLY_FOR_CARD = "Список для банку доступний лише для виплати на картку"
MONTHS = [
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
]


def _has_personal_data_right():
    user = frappe.session.user
    return user == "Administrator" or PERSONAL_DATA_RIGHT in frappe.get_roles(user)


def _account_title(doc):
    if not doc.get("cash_account") or not doc.get("cash_account_type"):
        return ""
    meta = frappe.get_meta(doc.cash_account_type)
    field = "title" if meta.has_field("title") else None
    return (frappe.db.get_value(doc.cash_account_type, doc.cash_account, field) if field else None) or doc.cash_account


def _tin(employee):
    individual = frappe.db.get_value("Employee", employee, "individual")
    return (frappe.db.get_value("Individual", individual, "tax_id") if individual else None) or ""


def purpose_text(doc):
    """Fixed payment purpose (set by task ZAR-085; docs do not define it): month in words and year."""
    period = frappe.utils.getdate(doc.pay_period)
    return f"Заробітна плата за {MONTHS[period.month - 1]} {period.year}"


def payroll_statement_context(doc):
    """Jinja method (hooks.py `jinja`): header, one row per employee, total, amount in words, signatures."""
    _check_right()
    show_tin = _has_personal_data_right()
    rows = []
    for index, row in enumerate(doc.employees, 1):
        employee = _employee(row.employee)
        rows.append({
            "index": index,
            "employee_name": employee["name"],
            "employee_number": employee["number"],
            "tin": _tin(row.employee) if show_tin else "",
            "amount": _money(row.amount),
        })
    total = sum(flt(r.amount) for r in doc.employees)
    return {
        **_header(doc),
        "account": _account_title(doc),
        "rows": rows,
        "total": _money(total),
        "total_in_words": amount_in_words_uk(total, "UAH"),
        "not_approved": NOT_APPROVED if doc.get("state") in (None, "draft") else "",
    }


def bank_list_rows(name):
    """Rows of the list for the bank: full name, IBAN, amount, purpose. Only for payout_method = card.

    The same rows go to the bank file (П15, гроші/обмін-з-банком.md)."""
    _check_right()
    doc = frappe.get_doc("Payroll Statement", name)
    doc.check_permission("read")
    if doc.payout_method != CARD:
        frappe.throw(BANK_ONLY_FOR_CARD)
    purpose = purpose_text(doc)
    return [
        {
            "employee_name": _employee(row.employee)["name"],
            "iban": row.iban or frappe.db.get_value("Employee", row.employee, "iban") or "",
            "amount": flt(row.amount),
            "purpose": purpose,
        }
        for row in doc.employees
    ]


def payroll_bank_list_context(doc):
    """Jinja method: header and the rows of bank_list_rows with amounts formatted, total."""
    rows = bank_list_rows(doc.name)
    total = sum(r["amount"] for r in rows)
    return {
        **_header(doc),
        "rows": [{**r, "amount": _money(r["amount"])} for r in rows],
        "total": _money(total),
        "not_approved": NOT_APPROVED if doc.get("state") in (None, "draft") else "",
    }
