"""Script Report «Profit And Loss» (FIN-006): skeleton; rows from the Income Expense register are FIN-361."""

import frappe
from frappe import _
from frappe.utils import add_months, get_first_day, get_last_day, getdate, nowdate

SOURCES = ["Доходи і витрати", "Фінансовий результат"]
PERIODICITIES = ["month", "quarter", "year", "none"]
VARIANTS = ["За напрямами", "За статтями", "За підрозділами", "Динаміка за місяцями"]

AMOUNT_PRECISION = 2
PERCENT_PRECISION = 1


def default_period(today=None):
    today = getdate(today or nowdate())
    return str(get_first_day(today)), str(get_last_day(today))


def _period_labels(filters):
    """Period keys between period_from and period_to for the chosen periodicity."""
    periodicity = filters.get("periodicity") or "month"
    if periodicity == "none" or not (filters.get("period_from") and filters.get("period_to")):
        return []
    start, end = getdate(filters.period_from), getdate(filters.period_to)
    step = {"month": 1, "quarter": 3, "year": 12}[periodicity]
    labels = []
    cursor = get_first_day(start)
    if periodicity == "quarter":
        cursor = cursor.replace(month=3 * ((cursor.month - 1) // 3) + 1)
    elif periodicity == "year":
        cursor = cursor.replace(month=1)
    while cursor <= end:
        if periodicity == "month":
            labels.append(cursor.strftime("%Y-%m"))
        elif periodicity == "quarter":
            labels.append(f"{cursor.year}-Q{(cursor.month - 1) // 3 + 1}")
        else:
            labels.append(str(cursor.year))
        cursor = add_months(cursor, step)
    return labels


def get_columns(filters):
    from hivefirm.finance.report.profit_and_loss.columns import get_columns as columns_of

    return columns_of(filters)


MONTHS_UK = [
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
]
FINANCIAL_RESULT = "Фінансовий результат"


def month_label(month):
    """«березень 2026»."""
    return f"{MONTHS_UK[month.month - 1]} {month.year}"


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


def validate_filters(filters):
    """Server checks of the parameters (FIN-360); returns warnings about open months."""
    from hivefirm.finance.choice import month_starts, open_months, report_organizations
    from hivefirm.finance.report.profit_and_loss.variants import validate_filters as validate_variant_filters

    validate_variant_filters(filters)

    if filters.get("period_from") and filters.get("period_to"):
        if getdate(filters.period_from) > getdate(filters.period_to):
            frappe.throw(_("Дата початку періоду не може бути пізніше дати закінчення"))

    organizations = report_organizations(filters.get("organization"))
    if filters.get("organization"):
        frappe.has_permission("Organization", "read", doc=filters.organization, throw=True)

    warnings = []
    if filters.get("source") == FINANCIAL_RESULT:
        if filters.get("department"):
            frappe.throw(_("Фінансовий результат не містить підрозділів"))
        if filters.get("income_expense_item") and not frappe.db.get_value(
            "Income Expense Item", filters.income_expense_item, "is_group"
        ):
            frappe.throw(_("Фінансовий результат не містить статей"))
        if filters.get("period_from") and filters.get("period_to"):
            warnings = [
                _("Місяць {0} не закрито").format(month_label(m))
                for m in open_months(filters, organizations)
            ]
    return warnings


def execute(filters=None):
    from hivefirm.finance.report.profit_and_loss.variants import apply as apply_variant

    filters = frappe._dict(filters or {})
    apply_variant(filters)
    warnings = validate_filters(filters)
    message = "<br>".join(warnings) if warnings else None
    for warning in warnings:
        frappe.msgprint(warning, indicator="orange", alert=True)
    data = []
    if filters.get("source", SOURCES[0]) == SOURCES[0]:
        from hivefirm.finance.report.profit_and_loss.columns import build_data

        data = build_data(filters)
    elif filters.get("source") == FINANCIAL_RESULT:
        from hivefirm.finance.report.profit_and_loss.fin_result_source import build_data

        data = build_data(filters)
    return get_columns(filters), data, message
