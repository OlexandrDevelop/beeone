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
    from beeone_app.company.settings import is_enabled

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


REPORT = "Income Expense Cash Report"
# the outer level of the variants: «За статтями» income / expense, «За напрямами» the business line, «За кварталами» none
VARIANT_LEVELS = {
    "За статтями": ["type", "income_expense_item"],
    "За напрямами": ["business_line", "income_expense_item"],
    "За кварталами": ["income_expense_item"],
}


def get_report_structure(filters=None):
    """The tab «Структура»: the levels of the variant (income / expense → item by default), the counterparty and the
    payment document and «Документ-реєстратор» may be added under the item. The resources are the amount of every period (and of «Всього») over
    its amount from the start of the year. «Книга обліку доходів (ФОП)» is a fixed form: one level, its line."""
    from beeone_app.ledger.report import structure
    from beeone_app.finance.report.income_expense_cash_report.book_variant import is_book
    from beeone_app.finance.report.income_expense_cash_report.calc import TOTAL, period_columns

    filters = frappe._dict(filters or {})
    resources = [(f"stack_{TOTAL}", "Total", ((TOTAL, "Total"), ("ytd", "Year To Date")))]
    if filters.get("period_from") and filters.get("period_to"):
        resources = [
            (f"stack_{key}", label, ((f"period_{key}", "Amount"), (f"ytd_{key}", "Year To Date")))
            for key, label in period_columns(filters)
        ] + resources
    if is_book(filters):
        return structure.form_structure()
    return structure.declare(
        [
            ("type", "Income / Expense"),
            ("business_line", "Business Line"),
            ("income_expense_item", "Income Expense Item"),
            ("counterparty", "Counterparty"),
            ("payment_document", "Payment Document"),
            ("registrar", "Документ-реєстратор"),
        ],
        VARIANT_LEVELS.get(filters.get("variant") or "За статтями", VARIANT_LEVELS["За статтями"]),
        resources,
    )


def apply_structure(filters, levels):
    """The levels the user chose give the layout: the business line outer → «За напрямами», income / expense outer →
    «За статтями», only the items → the items with their result (as «За кварталами», the periodicity stays). The item
    tree is always under the outer level; the counterparty and the document go under the item in the user's order."""
    from beeone_app.finance.report.income_expense_cash_report.calc import (
        EXTRA_GROUPINGS,
        VARIANT_ITEMS,
        VARIANT_LINES,
        VARIANT_QUARTERS,
    )

    if not levels:
        return filters
    if "business_line" in levels:
        filters._layout = VARIANT_LINES
    elif "type" in levels:
        filters._layout = VARIANT_ITEMS
    else:
        filters._layout = VARIANT_QUARTERS
    filters._extra_levels = [level for level in levels if level in EXTRA_GROUPINGS]
    return filters


def execute(filters=None):
    """The report with the tab «Структура» of the user: the levels and the resources «one under another»."""
    from beeone_app.ledger.report import structure

    settings = structure.settings_of(REPORT)
    filters = frappe._dict(filters or {})
    columns, rows = report_rows(filters, settings)
    return structure.stack(columns, rows, get_report_structure(filters), settings)


def report_rows(filters=None, settings=None):
    """Columns and rows of the variant `variant` (default «За статтями»); «Книга обліку доходів» is FIN-324, ytd/limit FIN-323."""
    from beeone_app.finance.report.income_expense_cash_report.book_variant import calculate_book, get_book_columns, is_book
    from beeone_app.finance.report.income_expense_cash_report.calc import apply_variant, calculate, get_report_columns

    _check_access()
    filters = frappe._dict(filters or {})
    validate_filters(filters)
    if is_book(filters):
        return get_book_columns(), calculate_book(filters)
    apply_variant(filters)
    from beeone_app.ledger.report import structure

    declared = get_report_structure(filters)
    levels = structure.chosen_levels(declared, settings or structure.settings_of(REPORT))
    if levels and levels != declared["default"]:
        apply_structure(filters, levels)
    return get_report_columns(filters), calculate(filters)
