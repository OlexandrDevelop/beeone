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
    from beeone_app.finance.report.profit_and_loss.columns import get_columns as columns_of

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
    from beeone_app.finance.choice import month_starts, open_months, report_organizations
    from beeone_app.finance.report.profit_and_loss.variants import validate_filters as validate_variant_filters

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


REPORT = "Profit And Loss"


def get_report_structure(filters=None):
    """The tab «Структура»: the outer level of the variant (business line by default, the department, or none) over
    the groups and items of the result, which are the blank of the report. The resources are the amount over its
    share of the income and the gross profit over the net result."""
    from beeone_app.ledger.report import structure
    from beeone_app.finance.report.profit_and_loss.variants import resolve_outer_group

    outer = resolve_outer_group(frappe._dict(filters or {}))
    return structure.declare(
        [("business_line", "Business Line"), ("department", "Department"), ("income_expense_item", "Income Expense Item"),
         ("registrar", "Документ-реєстратор")],
        [outer, "income_expense_item"] if outer else ["income_expense_item"],
        [
            ("amount_share", "Сума", (("amount", "Сума"), ("share", "% від доходів"))),
            ("result", "Результат", (("gross_profit", "Валовий прибуток"), ("net_result", "Чистий результат"))),
        ],
        3,
    )


def apply_structure(filters, settings):
    """The levels the user chose give the outer grouping (the first of business line / department, none without
    them); an outer grouping given in the parameters stays. «Фінансовий результат» has no departments."""
    from beeone_app.ledger.report import structure

    if filters.get("outer_group") or filters.get("group_by"):
        return filters
    levels = structure.chosen_levels(get_report_structure(filters), settings)
    if not levels:
        return filters
    outer = next((level for level in levels if level in ("business_line", "department")), None)
    if outer == "department" and filters.get("source") == FINANCIAL_RESULT:
        return filters
    filters.outer_group = outer or "none"
    return filters


def execute(filters=None):
    """The report with the tab «Структура» of the user: the outer level and the resources «one under another»."""
    from beeone_app.ledger.report import structure

    settings = structure.settings_of(REPORT)
    filters = frappe._dict(filters or {})
    columns, data, message = report_rows(filters, settings)
    columns, data = structure.stack(columns, data, get_report_structure(filters), settings)
    return columns, data, message


def report_rows(filters=None, settings=None):
    from beeone_app.ledger.report import structure
    from beeone_app.finance.report.profit_and_loss.variants import apply as apply_variant

    filters = frappe._dict(filters or {})
    apply_structure(filters, settings or structure.settings_of(REPORT))
    apply_variant(filters)
    warnings = validate_filters(filters)
    message = "<br>".join(warnings) if warnings else None
    for warning in warnings:
        frappe.msgprint(warning, indicator="orange", alert=True)
    data = []
    if filters.get("source", SOURCES[0]) == SOURCES[0]:
        from beeone_app.finance.report.profit_and_loss.columns import build_data

        data = build_data(filters)
        levels = structure.chosen_levels(get_report_structure(filters), settings or structure.settings_of(REPORT))
        if levels and "registrar" in levels:
            # «Документ-реєстратор»: the documents of the movements under the item rows (the source «Фінансовий
            # результат» has no items, its records are all of the month closing)
            from beeone_app.finance.report.profit_and_loss.calc import add_registrars

            data = add_registrars(data, filters)
    elif filters.get("source") == FINANCIAL_RESULT:
        from beeone_app.finance.report.profit_and_loss.fin_result_source import build_data

        data = build_data(filters)
    return get_columns(filters), data, message
