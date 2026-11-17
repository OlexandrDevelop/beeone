"""Script Report «Profit And Loss» (FIN-006): skeleton; calculation belongs to FIN-361…FIN-367."""

import frappe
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
    columns = [{"fieldname": "row_label", "label": "Item", "fieldtype": "Data", "width": 260}]
    for label in _period_labels(filters):
        columns.append({"fieldname": f"period_{label}", "label": label, "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 130})
    columns += [
        {"fieldname": "total", "label": "Total", "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "amount", "label": "Amount", "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "share", "label": "Share Of Income, %", "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 120},
        {"fieldname": "gross_profit", "label": "Gross Profit", "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "net_result", "label": "Net Result", "fieldtype": "Currency", "precision": AMOUNT_PRECISION, "width": 140},
        {"fieldname": "margin", "label": "Margin, %", "fieldtype": "Percent", "precision": PERCENT_PRECISION, "width": 110},
    ]
    return columns


def execute(filters=None):
    filters = frappe._dict(filters or {})
    return get_columns(filters), []
