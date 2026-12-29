# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Print forms of Hire Transfer Dismissal: orders П-1, П-5, П-4 (ZAR-028).

Source of truth: docs/зарплата/кадрове-переміщення.md, "Друковані форми" and "Відкриті питання".
Always Ukrainian (regulated forms, Minstat order of 05.12.2008 No 489): the texts here and in the
templates do not depend on the user's language and are not translated.
"""

import frappe
from frappe.utils import flt, formatdate

from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form import can_see_rates

ORDER_SUFFIX = "-к"
DASH = "—"
KIND_LABELS = {"hire": "Прийом", "transfer": "Переведення", "dismissal": "Звільнення"}
TITLES = {
    "hire": ("Наказ про прийом на роботу", "П-1"),
    "transfer": ("Наказ про переведення", "П-5"),
    "dismissal": ("Наказ про звільнення", "П-4"),
}
EMPLOYMENT_TYPES = {"main": "Основне місце роботи", "part_time": "За сумісництвом", "civil_contract": "Цивільно-правовий договір"}
TRANSFER_BASIS = "заява працівника, угода сторін"


def _date(value):
    return formatdate(value, "dd.mm.yyyy") if value else ""


def _money(value):
    return f"{flt(value):,.2f}".replace(",", "\u00a0").replace(".", ",")


def _title(table, name, field="title"):
    return (frappe.db.get_value(table, name, field) if name else None) or ""


def _signer(organization, kind, on_date):
    """Responsible person of the kind valid on the document date: name and position on that date."""
    row = frappe.db.get_value(
        "Responsible Person",
        {"organization": organization, "responsible_kind": kind, "deletion_mark": 0, "valid_from": ["<=", on_date]},
        ["person_name", "position_name"], as_dict=True, order_by="valid_from desc",
    )
    return {"name": (row or {}).get("person_name") or "", "position": (row or {}).get("position_name") or ""}


def _position(position):
    values = frappe.db.get_value("Position", position, ["title", "title_genitive"], as_dict=True) if position else None
    return values or {}


def get_context(doc, kind):
    """Context of the order: one block (page) per row of the employees table."""
    if doc.operation_kind != kind:
        frappe.throw(f"Ця форма друкується лише для виду операції „{KIND_LABELS[kind]}“")
    title, form = TITLES[kind]
    org = frappe.db.get_value("Organization", doc.organization, ["full_name", "title", "edrpou"], as_dict=True) or {}
    see_rates = can_see_rates()
    rows = []
    for row in doc.employees:
        employee = frappe.db.get_value("Employee", row.employee, ["employee_number", "title", "individual"], as_dict=True) or {}
        full_name = _title("Individual", employee.get("individual"), "full_name") or employee.get("title") or row.employee
        position = _position(row.position)
        rows.append({
            "employee_name": full_name,
            "employee_number": employee.get("employee_number") or "",
            "department": _title("Business Unit", row.department),
            "position": (position.get("title_genitive") or position.get("title") or "") if kind == "hire" else position.get("title") or "",
            "effective_date": _date(row.effective_date),
            "employment_type": EMPLOYMENT_TYPES.get(row.employment_type, ""),
            "work_schedule": _title("Work Schedule", row.work_schedule),
            "salary": _money(row.salary_amount) if see_rates and row.salary_amount is not None else DASH,
            "basis": TRANSFER_BASIS if kind == "transfer" else (row.dismissal_reason or ""),
            "dismissal_reason": row.dismissal_reason or "",
        })
    return {
        "title": title,
        "form": form,
        "organization": org.get("full_name") or org.get("title") or doc.organization,
        "edrpou": org.get("edrpou") or "",
        "number": f"{doc.get('number') or doc.name}{ORDER_SUFFIX}",
        "date": _date(doc.posting_date),
        "rows": rows,
        "head": _signer(doc.organization, "head", doc.posting_date),
        "chief_accountant": _signer(doc.organization, "chief_accountant", doc.posting_date),
    }


def hire_order_context(doc):
    """Jinja method (hooks.py `jinja`)."""
    return get_context(doc, "hire")


def transfer_order_context(doc):
    return get_context(doc, "transfer")


def dismissal_order_context(doc):
    return get_context(doc, "dismissal")
