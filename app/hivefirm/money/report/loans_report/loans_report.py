"""GRO-347 report structure: Loans Report (1C: ОСВ по рахунках 50, 60, 684; HiveBooks ua_loans_report).

Source of truth: docs/гроші/звіт-кредити-і-позики.md, "Параметри і відбори". This module holds the
filter contract, the defaults and the server checks; the calculation, variants, drill-down and
layout belong to the next tasks.
"""

import frappe
from frappe.utils import getdate, today

LOAN_KINDS = ("bank_credit", "loan", "repayable_aid")

MESSAGE_PERIOD_REQUIRED = "Вкажіть період звіту"
MESSAGE_PERIOD_ORDER = "Дата початку періоду пізніша за дату кінця"
MESSAGE_ORGANIZATION_REQUIRED = "Вкажіть організацію"
MESSAGE_ORGANIZATION = "Організація недоступна"
MESSAGE_LOAN_KIND = "Невірний вид кредиту"


def get_default_filters():
    """Default parameters: the main organization, the current year to date, open loans only."""
    from hivefirm.company.settings import get_setting

    current = getdate(today())
    return {
        "organization": get_setting("default_organization") or None,
        "date_from": current.replace(month=1, day=1),
        "date_to": current,
        "open_only": 1,
    }


def _allowed_organizations():
    """The organizations the session user may use (User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    if not entries:
        return None
    return [entry.get("doc") for entry in entries]


def validate_filters(filters):
    """Server check of the parameters: required ones, period order, loan kind, organization access, loan choice."""
    from hivefirm.money.report.loans_report.loans_report_form import validate_loan

    filters = frappe._dict(filters or {})
    if not filters.get("organization"):
        frappe.throw(MESSAGE_ORGANIZATION_REQUIRED)
    if not filters.get("date_from") or not filters.get("date_to"):
        frappe.throw(MESSAGE_PERIOD_REQUIRED)
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(MESSAGE_PERIOD_ORDER)
    if filters.get("loan_kind") and filters.loan_kind not in LOAN_KINDS:
        frappe.throw(MESSAGE_LOAN_KIND)
    allowed = _allowed_organizations()
    if allowed is not None and filters.organization not in allowed:
        frappe.throw(MESSAGE_ORGANIZATION)
    validate_loan(filters)
    return filters


def get_columns(filters=None):
    return [{"fieldname": "label", "label": "Кредитор / кредит", "fieldtype": "Data", "width": 300}]


def execute(filters=None):
    """Validated filters -> (columns, rows); the calculation is not part of the structure task."""
    filters = validate_filters(filters)
    return get_columns(filters), []
