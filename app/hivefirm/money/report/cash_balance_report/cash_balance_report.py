"""GRO-019 report structure: Cash Balance Report (1C: Отчет «Денежные средства»).

Defines the filter contract, the defaults and the server check of
docs/гроші/звіт-грошові-кошти.md only; the columns and rows (report_engine.compose over the
Cash Balance register), the filter dependencies, variants and drill-down belong to GRO-310..313.
"""

import frappe
from frappe.utils import getdate, today

CASH_KINDS = ("cash", "bank")
AMOUNT_IN_VALUES = ("cash_currency", "base_currency")

MESSAGE_PERIOD_REQUIRED = "Вкажіть період звіту"
MESSAGE_PERIOD_ORDER = "Дата початку періоду пізніша за дату кінця"
MESSAGE_ORGANIZATION = "Організація недоступна"
MESSAGE_CASH_KIND = "Невірний тип грошових коштів"
MESSAGE_AMOUNT_IN = "Невірне значення «Показувати в валюті»"


def get_default_filters():
    """Default parameters: the current month to date, base currency, transit money when acquiring is on."""
    from hivefirm.company.settings import is_enabled

    current = getdate(today())
    return {
        "period_from": current.replace(day=1),
        "period_to": current,
        "amount_in": "base_currency",
        "show_in_transit": 1 if is_enabled("use_acquiring") else 0,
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
    """Server check of the parameters: required ones, period order, enumerations, organization access."""
    filters = frappe._dict(filters or {})
    if not filters.get("period_from") or not filters.get("period_to"):
        frappe.throw(MESSAGE_PERIOD_REQUIRED)
    if getdate(filters.period_from) > getdate(filters.period_to):
        frappe.throw(MESSAGE_PERIOD_ORDER)
    if filters.get("cash_kind") and filters.cash_kind not in CASH_KINDS:
        frappe.throw(MESSAGE_CASH_KIND)
    if not filters.get("amount_in"):
        filters.amount_in = "base_currency"
    if filters.amount_in not in AMOUNT_IN_VALUES:
        frappe.throw(MESSAGE_AMOUNT_IN)
    organization = filters.get("organization")
    if organization:
        allowed = _allowed_organizations()
        if allowed is not None and organization not in allowed:
            frappe.throw(MESSAGE_ORGANIZATION)
    return filters


def get_columns():
    return []


def execute(filters=None):
    """Return the validated empty set; columns and rows are produced by GRO-311."""
    validate_filters(filters)
    return get_columns(), []
