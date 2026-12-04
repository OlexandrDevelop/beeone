# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-252: report structure of the «Tax Differences Report» (податкові різниці).

Source of truth: docs/бухоблік/звіт-податкові-різниці.md. Parameters, defaults, period checks, the income threshold of
the previous year (PKU art. 134.1.1), columns, grouping by kind and the report header; the amounts of the kinds are
calculated by the registry beeone_app.ledger.tax_differences.
"""

import frappe
from frappe import _
from frappe.utils import add_years, flt, getdate, nowdate

from beeone_app.ledger.report import structure
from beeone_app.ledger.tax_differences import AMORTIZATION_KIND, kind_rows

REPORT = "Tax Differences Report"
ROLES = ("Головний бухгалтер", "Адміністратор")
DEFAULT_THRESHOLD = 40000000
INCOME_LINES = ("2000", "2120", "2220", "2240")  # F2: net sales income + other income
QUARTER_ENDS = ((3, 31), (6, 30), (9, 30), (12, 31))
VARIANTS = ("Податкові різниці", "Амортизація за активами")
DEFAULT_VARIANT = VARIANTS[0]
TOTAL_LABEL = "Усього коригування"

NO_ACCESS = "Немає доступу до звіту «Податкові різниці»"
PARAMETER_REQUIRED = "Не заповнено параметр звіту: {0}"
PERIOD_START = "Початок періоду має бути 1 січня"
PERIOD_END = "Кінець періоду має бути кінцем кварталу, півріччя, 9 місяців або року"
PERIOD_YEAR = "Початок і кінець періоду мають бути в одному році"
NOT_PROFIT_TAX_PAYER = "Організація «{0}» не є платником податку на прибуток"
UNKNOWN_VARIANT = "Невідомий варіант звіту: {0}"


def check_access():
    if frappe.session.user != "Administrator" and not set(ROLES) & set(frappe.get_roles()):
        frappe.throw(_(NO_ACCESS), frappe.PermissionError)


def last_quarter_end(today=None):
    """The end of the last completed quarter."""
    today = getdate(today or nowdate())
    month = 3 * ((today.month - 1) // 3)
    if month == 0:
        return getdate(f"{today.year - 1}-12-31")
    return frappe.utils.get_last_day(getdate(f"{today.year}-{month:02d}-01"))


def _main_organization():
    from beeone_app.company.settings import get_setting

    user_default = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return user_default or get_setting("default_organization")


def defaults(today=None):
    """Default parameters: the whole year up to the end of the last quarter, the main organization."""
    date_to = last_quarter_end(today)
    return {
        "organization": _main_organization(),
        "date_from": getdate(f"{date_to.year}-01-01"),
        "date_to": date_to,
        "variant": DEFAULT_VARIANT,
    }


def is_profit_tax_payer(organization, on_date):
    from beeone_app.company.policy import policy_on_date

    policy = policy_on_date(organization, on_date)
    return bool(policy) and policy.get("tax_system") == "general"


def income_threshold(organization, on_date):
    from beeone_app.company.tax_parameters import tax_parameter

    value = tax_parameter("profit_diff_income_threshold", organization, on_date)
    return flt(DEFAULT_THRESHOLD if value is None else value, 2)


def previous_year_income(organization, year):
    """Income of the year before `year`: F2 line 2000 plus other income (lines 2120, 2220, 2240)."""
    from beeone_app.ledger.data.f2_lines_section1 import F2_SECTION1_LINES
    from beeone_app.ledger.report.income_statement_f2.formulas import evaluate

    lines = [line for line in F2_SECTION1_LINES if line[0] in INCOME_LINES]
    values = evaluate(lines, organization, getdate(f"{year - 1}-01-01"), getdate(f"{year - 1}-12-31"))
    return flt(sum(values[code] for code in INCOME_LINES), 2)


def resolve_apply_differences(organization, date_from, date_to, requested=None):
    """1 when the income of the previous year exceeds the threshold; otherwise the requested value.

    Ledger Policy has no «apply differences» flag, so without a requested value the payer is considered not applying.
    """
    income = previous_year_income(organization, getdate(date_from).year)
    if income > income_threshold(organization, date_to):
        return 1
    return 1 if requested in (1, "1", True) else 0


@frappe.whitelist()
def default_apply_differences(organization, date_to):
    check_access()
    return resolve_apply_differences(organization, f"{getdate(date_to).year}-01-01", date_to)


def validate_filters(filters):
    for key in ("organization", "date_from", "date_to"):
        if not filters.get(key):
            frappe.throw(_(PARAMETER_REQUIRED).format(_(key)))
    date_from, date_to = getdate(filters.date_from), getdate(filters.date_to)
    if (date_from.month, date_from.day) != (1, 1):
        frappe.throw(_(PERIOD_START))
    if (date_to.month, date_to.day) not in QUARTER_ENDS:
        frappe.throw(_(PERIOD_END))
    if date_from.year != date_to.year:
        frappe.throw(_(PERIOD_YEAR))
    if filters.variant not in VARIANTS:
        frappe.throw(_(UNKNOWN_VARIANT).format(filters.variant))
    frappe.has_permission("Organization", "read", doc=filters.organization, throw=True)
    if not is_profit_tax_payer(filters.organization, date_to):
        frappe.throw(_(NOT_PROFIT_TAX_PAYER).format(filters.organization))
    return date_from, date_to


def prepare(filters):
    check_access()
    filters = frappe._dict(filters or {})
    for key, value in defaults().items():
        if filters.get(key) in (None, ""):
            filters[key] = value
    date_from, date_to = validate_filters(filters)
    filters.income = previous_year_income(filters.organization, date_from.year)
    filters.threshold = income_threshold(filters.organization, date_to)
    filters.apply_differences = resolve_apply_differences(
        filters.organization, date_from, date_to, filters.get("apply_differences")
    )
    return filters


def get_columns(filters=None):
    return [
        {"fieldname": "kind", "label": _("Difference Kind"), "fieldtype": "Data", "width": 360},
        {"fieldname": "article", "label": _("PKU Article"), "fieldtype": "Data", "width": 160},
        {"fieldname": "account", "label": _("Account"), "fieldtype": "Link", "options": "Ledger Account", "width": 90},
        {"fieldname": "book_amount", "label": _("Book Amount"), "fieldtype": "Currency", "precision": 2, "width": 150},
        {"fieldname": "tax_amount", "label": _("Tax Amount"), "fieldtype": "Currency", "precision": 2, "width": 150},
        {"fieldname": "adjustment", "label": _("Adjustment"), "fieldtype": "Currency", "precision": 2, "width": 150},
    ]


def get_rows(filters):
    """Kind → component rows and the bold total; nothing is calculated when differences are not applied."""
    if not filters.apply_differences:
        return []
    only = AMORTIZATION_KIND if filters.variant == VARIANTS[1] else None
    rows = kind_rows(filters.organization, filters.date_from, filters.date_to, only)
    total = flt(sum(row["adjustment"] for row in rows if not row["indent"]), 2)
    rows.append(
        {
            "kind": _(TOTAL_LABEL),
            "article": "",
            "book_amount": None,
            "tax_amount": None,
            "adjustment": total,
            "indent": 0,
            "bold": 1,
        }
    )
    return rows


def get_report_summary(filters):
    return [
        {"label": _("Previous Year Income"), "value": filters.income, "datatype": "Currency", "indicator": "Blue"},
        {"label": _("Income Threshold"), "value": filters.threshold, "datatype": "Currency", "indicator": "Blue"},
    ]


def get_message(filters):
    text = "{0}: {1}; {2}: {3} – {4}".format(
        _("Organization"), filters.organization, _("Period"), getdate(filters.date_from), getdate(filters.date_to)
    )
    if not filters.apply_differences:
        text += "<br>" + _("Tax differences are not applied: the report shows only the income and the threshold")
    return text


def get_report_structure(filters=None):
    """The tab «Структура»: the kinds of the differences with their components (the only level: the amount of a kind
    is calculated by its rule, not summed from the components); the resource is the book amount over the tax one."""
    return structure.declare(
        [("kind", "Difference Kind")],
        resources=[("amount", "Amount", (("book_amount", "Book Amount"), ("tax_amount", "Tax Amount")))],
    )


def execute(filters=None):
    filters = prepare(filters)
    columns, data = structure.stack(
        get_columns(filters), get_rows(filters), get_report_structure(filters), structure.settings_of(REPORT),
        bold=False,
    )
    return columns, data, get_message(filters), None, get_report_summary(filters)
