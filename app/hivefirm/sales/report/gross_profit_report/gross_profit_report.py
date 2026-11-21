"""Script Report «Gross Profit Report» (PRD-015): skeleton with parameters, columns and rights; figures PRD-180, grouping and variants PRD-181."""

import frappe
from frappe import _
from frappe.utils import get_first_day, getdate, nowdate

from hivefirm.company import currency_rates
from hivefirm.sales.report.gross_profit_report import metrics

COST_RIGHT = "Бачити собівартість"
REPORT_ROLES = ("Керівник", "Бухгалтер", "Адміністратор")

AMOUNT_PRECISION = 2
QTY_PRECISION = 3
PERCENT_PRECISION = 1


def default_dates(today=None):
    """date_from = first day of the month, date_to = today."""
    today = getdate(today or nowdate())
    return str(get_first_day(today)), str(today)


def get_columns():
    def money(fieldname, label):
        return {"fieldname": fieldname, "label": label, "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140}

    def percent(fieldname, label):
        return {"fieldname": fieldname, "label": label, "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 110}

    return [
        {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit", "width": 160},
        {"fieldname": "item", "label": "Item", "fieldtype": "Link", "options": "Item", "width": 200},
        money("revenue", "Revenue (Excl. VAT)"),
        money("cost", "Cost"),
        money("gross_profit", "Gross Profit"),
        percent("margin_percent", "Margin, %"),
        percent("markup_percent", "Markup, %"),
        {"fieldname": "qty", "label": "Quantity", "fieldtype": "Float", "precision": QTY_PRECISION, "width": 110},
        money("profit_per_unit", "Profit Per Unit"),
        percent("profit_share", "Profit Share, %"),
    ]


def check_access():
    """The report opens only with the right «Бачити собівартість» (and one of the report roles)."""
    roles = set(frappe.get_roles())
    if "Administrator" in roles:
        return
    if COST_RIGHT not in roles or not roles.intersection(REPORT_ROLES):
        frappe.throw(_("Недостатньо прав для перегляду собівартості"), frappe.PermissionError)


def validate_filters(filters):
    if not filters.get("date_from"):
        filters.date_from = frappe.utils.get_first_day(frappe.utils.today())
    if not filters.get("date_to"):
        filters.date_to = frappe.utils.today()
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_("Кінець періоду раніше за початок"))


REGISTER = "Sales Register"
FILTER_FIELDS = ("organization", "counterparty", "item", "department", "responsible", "business_line")
DEFAULT_GROUP_BY = ("department", "item")


def get_data(filters):
    """Register rows (by department and item, as the default grouping) with the PRD-180 figures."""
    condition = [
        [REGISTER, "posting_date", ">=", getdate(filters.date_from)],
        [REGISTER, "posting_date", "<=", getdate(filters.date_to)],
    ]
    for field in FILTER_FIELDS:
        if filters.get(field):
            condition.append([REGISTER, field, "=", filters[field]])
    if filters.get("only_costed"):
        condition.append([REGISTER, "cost", "!=", 0])

    register_rows = frappe.get_list(
        REGISTER,
        filters=condition,
        fields=[*DEFAULT_GROUP_BY, {"SUM": "amount", "as": "amount"}, {"SUM": "cost", "as": "cost"}, {"SUM": "qty", "as": "qty"}],
        group_by=", ".join(DEFAULT_GROUP_BY),
        limit_page_length=0,
    )
    rows = []
    for register_row in register_rows:
        row = metrics.build_row(register_row)
        row.update({field: register_row.get(field) for field in DEFAULT_GROUP_BY})
        rows.append(row)
    metrics.add_profit_share(rows)
    rows.sort(key=lambda r: r["gross_profit"], reverse=True)

    currency = filters.get("display_currency")
    if currency:
        # rate on the end of the period; the register is kept in the accounting currency
        rate = currency_rates.require_rate(currency, filters.date_to)
        metrics.convert(rows, rate["multiplicity"] / rate["rate"])
    return rows


def execute(filters=None):
    filters = frappe._dict(filters or {})
    check_access()
    validate_filters(filters)
    return get_columns(), get_data(filters)
