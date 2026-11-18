"""FIN-004 report structure: Income Expense Cash Report.

Calculation of the rows is in calc.py (FIN-321…FIN-325) and parameter checks to
FIN-320; this module defines the filter, column and variant contract only.
"""

from copy import deepcopy

import frappe
from frappe import _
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


def cash_organizations(on_date):
    """Organizations readable by the user whose accounting policy on `on_date` has the cash method."""
    result = []
    for organization in frappe.get_list("Organization", pluck="name"):
        policy = frappe.get_all(
            "Accounting Policy",
            filters={"organization": organization, "valid_from": ["<=", getdate(on_date)]},
            fields=["cash_basis_income_expense"],
            order_by="valid_from desc, creation desc",
            limit=1,
        )
        if policy and policy[0].cash_basis_income_expense:
            result.append(organization)
    return result


def expand_item_group(item):
    """A group of items stands for itself and all its descendants."""
    if not item:
        return []
    values = frappe.db.get_value("Income Expense Item", item, ["lft", "rgt", "is_group"], as_dict=True)
    if not values or not values.is_group:
        return [item]
    return frappe.get_all(
        "Income Expense Item",
        filters={"lft": [">=", values.lft], "rgt": ["<=", values.rgt]},
        pluck="name",
    )


@frappe.whitelist()
def organization_query(filters=None):
    """Filters of the `organization` choice: only organizations with the cash method on `period_to`."""
    import json

    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = filters or {}
    names = cash_organizations(filters.get("period_to") or nowdate())
    return {"name": ["in", names or [""]]}


def validate_filters(filters):
    """Server checks of the parameters (FIN-320); returns the organizations the report covers."""
    from hivefirm.company.settings import is_enabled

    if not is_enabled("use_cash_basis_reporting"):
        frappe.throw(_("Облік доходів і витрат касовим методом не ввімкнено"))

    if getdate(filters.period_from) > getdate(filters.period_to):
        frappe.throw(_("Дата початку періоду не може бути пізніше дати закінчення"))

    allowed = cash_organizations(filters.period_to)
    organization = filters.get("organization")
    if organization:
        frappe.has_permission("Organization", "read", doc=organization, throw=True)
        if organization not in allowed:
            title = frappe.db.get_value("Organization", organization, "title") or organization
            frappe.throw(_("Організація „{0}“ не веде облік касовим методом").format(title))
        organizations = [organization]
    else:
        organizations = allowed

    filters.organizations = organizations
    filters.income_expense_items = expand_item_group(filters.get("income_expense_item"))
    return organizations


def execute(filters=None):
    """Columns and rows of the variant `variant` (default «За статтями»); «Книга обліку доходів» is FIN-324, ytd/limit FIN-323."""
    from hivefirm.finance.report.income_expense_cash_report.book_variant import calculate_book, get_book_columns, is_book
    from hivefirm.finance.report.income_expense_cash_report.calc import apply_variant, calculate, get_report_columns

    _check_access()
    filters = frappe._dict(filters or {})
    validate_filters(filters)
    if is_book(filters):
        return get_book_columns(), calculate_book(filters)
    apply_variant(filters)
    return get_report_columns(filters), calculate(filters)
