"""GRO-021 Payment Calendar Report structure.

Parameter dependencies (GRO-318), the calculation (GRO-319), variants and
drill-down (GRO-320) and formatting (GRO-321) belong to the behavior tasks;
this module defines the filter contract, the defaults and the server checks
of docs/гроші/звіт-платіжний-календар.md only. The report_engine.compose
layer does not exist in the code yet, so `execute` is a plain Script Report
entry point that returns an empty result.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import add_days, date_diff, getdate, nowdate

ROLES = ("Бухгалтер-обліковець", "Керівник", "Менеджер з продажу")
PERIODICITY = ("day", "week", "month")
DIRECTIONS = ("receipt", "payment")
MAX_DAYS = 366
DEFAULT_DAYS = 30

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "currency", "label": "Currency", "fieldtype": "Link", "options": "Currency", "reqd": 1},
    {"fieldname": "periodicity", "label": "Periodicity", "fieldtype": "Select", "options": "\n".join(PERIODICITY), "default": "day", "reqd": 1},
    {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "options": "Counterparty"},
    {"fieldname": "cash_flow_item", "label": "Cash Flow Item", "fieldtype": "Link", "options": "Cash Flow Item"},
    {"fieldname": "include_overdue", "label": "Include Overdue", "fieldtype": "Check", "default": "1"},
    {"fieldname": "direction", "label": "Direction", "fieldtype": "Select", "options": "\n" + "\n".join(DIRECTIONS)},
]


def get_filters():
    """Return an independent copy of the filter definitions."""
    return deepcopy(FILTERS)


def get_default_filters(today=None):
    """Defaults: today … today + 30 days, daily, accounting currency, overdue included, both directions."""
    from hivefirm.company.settings import get_setting

    today = getdate(today or nowdate())
    return {
        "period_from": str(today),
        "period_to": str(add_days(today, DEFAULT_DAYS)),
        "currency": get_setting("accounting_currency"),
        "periodicity": "day",
        "include_overdue": 1,
        "direction": "",
    }


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def validate_filters(filters):
    """Server checks of the parameters; the user's access is checked as well."""
    from hivefirm.company.settings import get_setting, is_enabled

    _check_access()
    filters = frappe._dict(filters or {})

    if not filters.period_from or not filters.period_to:
        frappe.throw(_("Вкажіть період звіту"))
    period_from, period_to = getdate(filters.period_from), getdate(filters.period_to)
    if period_from > period_to:
        frappe.throw(_("Дата початку періоду пізніша за дату кінця"))
    if date_diff(period_to, period_from) > MAX_DAYS:
        frappe.throw(_("Період не може перевищувати 366 днів"))

    currency = filters.currency or get_setting("accounting_currency")
    if currency != get_setting("accounting_currency") and not is_enabled("use_multi_currency"):
        frappe.throw(_("Валюта звіту відрізняється від валюти обліку, але облік у валютах вимкнено"))

    if (filters.periodicity or "day") not in PERIODICITY:
        frappe.throw(_("Періодичність має бути: день, тиждень або місяць"))
    if filters.direction and filters.direction not in DIRECTIONS:
        frappe.throw(_("Напрям має бути порожнім, «Надходження» або «Виплата»"))

    if filters.organization:
        if not frappe.db.exists("Organization", filters.organization) or not frappe.has_permission(
            "Organization", "read", doc=filters.organization
        ):
            frappe.throw(_("Організація недоступна"))
    return filters


def execute(filters=None):
    """Skeleton: checks the parameters and returns an empty result."""
    validate_filters(filters)
    return [], []
