"""Script Report «Gross Profit Report» (PRD-015): skeleton with parameters, columns and rights; figures are PRD-180, PRD-181."""

import frappe
from frappe import _
from frappe.utils import get_first_day, getdate, nowdate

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
        frappe.throw(_("Немає права «Бачити собівартість»"), frappe.PermissionError)


def validate_filters(filters):
    if not (filters.get("date_from") and filters.get("date_to")):
        frappe.throw(_("Вкажіть початок і кінець періоду"))
    if getdate(filters.date_from) > getdate(filters.date_to):
        frappe.throw(_("Дата початку періоду не може бути пізніше дати закінчення"))


def execute(filters=None):
    filters = frappe._dict(filters or {})
    check_access()
    validate_filters(filters)
    # rows from the Sales Register are PRD-180, grouping and variants PRD-181
    return get_columns(), []
