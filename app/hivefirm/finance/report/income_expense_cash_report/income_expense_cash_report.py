"""FIN-004 report structure: Income Expense Cash Report.

Calculation of the rows belongs to FIN-321…FIN-325 and parameter checks to
FIN-320; this module defines the filter, column and variant contract only.
"""

from copy import deepcopy

import frappe
from frappe.utils import add_months, get_first_day, get_last_day, getdate, nowdate

REF_DOCTYPE = "Income Expense Cash Basis"
ROLES = ("Керівник", "Бухгалтер-обліковець", "Адміністратор")
PERIODICITY = ("month", "quarter", "year", "none")

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "business_line", "label": "Business Line", "fieldtype": "Link", "options": "Business Line"},
    {"fieldname": "income_expense_item", "label": "Income Expense Item", "fieldtype": "Link", "options": "Income Expense Item"},
    {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "options": "Counterparty"},
    {"fieldname": "payment_document_type", "label": "Payment Document Type", "fieldtype": "Link", "options": "DocType"},
    {"fieldname": "payment_document", "label": "Payment Document", "fieldtype": "Dynamic Link", "options": "payment_document_type"},
    {"fieldname": "periodicity", "label": "Periodicity", "fieldtype": "Select", "options": "\n".join(PERIODICITY), "default": "month", "reqd": 1},
    {"fieldname": "cumulative_ytd", "label": "Cumulative From Year Start", "fieldtype": "Check", "default": "0"},
]

COLUMNS = [
    {"fieldname": "income", "label": "Income", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "expense", "label": "Expense", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "result", "label": "Result", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "total", "label": "Total", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "ytd", "label": "Year To Date", "fieldtype": "Currency", "precision": 2, "width": 140},
    {"fieldname": "limit_share", "label": "Limit Share", "fieldtype": "Percent", "precision": 1, "width": 120},
]

VARIANTS = [
    {"name": "За статтями", "grouping": ["type", "income_expense_item"]},
    {"name": "За напрямами", "grouping": ["business_line", "income_expense_item"]},
    {"name": "За кварталами", "grouping": ["income_expense_item", "quarter"]},
    {"name": "Книга обліку доходів (ФОП)", "grouping": ["date", "payment_document"], "only": "income"},
]


def get_filters():
    """Return an independent copy of the filter definitions."""
    return deepcopy(FILTERS)


def get_columns(filters=None):
    """Return the column definitions; `ytd` only with `cumulative_ytd`, when filters are given."""
    columns = deepcopy(COLUMNS)
    if filters is not None and not _flag(filters.get("cumulative_ytd")):
        columns = [c for c in columns if c["fieldname"] != "ytd"]
    return columns


def get_variants():
    """Return an independent copy of the report variants."""
    return deepcopy(VARIANTS)


def get_default_filters(today=None):
    """Defaults: the current quarter, monthly periodicity, no year-to-date column."""
    today = getdate(today or nowdate())
    first = get_first_day(today.replace(month=3 * ((today.month - 1) // 3) + 1, day=1))
    return {
        "period_from": str(first),
        "period_to": str(get_last_day(add_months(first, 2))),
        "periodicity": "month",
        "cumulative_ytd": 0,
    }


def _flag(value):
    return str(value or 0) not in ("0", "", "False", "false")


def _check_access():
    if frappe.session.user == "Administrator":
        return
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(frappe._("Not permitted"), frappe.PermissionError)


def execute(filters=None):
    """Return columns and rows; the structure returns no rows until FIN-321."""
    _check_access()
    filters = frappe._dict(filters or {})
    return get_columns(filters), []
