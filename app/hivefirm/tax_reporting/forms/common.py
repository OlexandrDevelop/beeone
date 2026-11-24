# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Shared helpers of the forms: the balances and the turnovers of the accounts from «Ledger Entry», the units."""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe.utils import add_days, flt, getdate

COLUMNS = [
    {"fieldname": "line_code", "label": "Код рядка", "fieldtype": "Data", "width": 90},
    {"fieldname": "line_name", "label": "Показник", "fieldtype": "Data", "width": 420},
    {"fieldname": "value", "label": "Значення", "fieldtype": "Float", "width": 140},
]
PASSED, WARNING, ERROR = "Пройдено", "Попередження", "Помилка"


def _like(prefixes):
    return " or ".join(["{col} like %s"] * len(prefixes)), [f"{p}%" for p in prefixes]


def balance(organization, prefixes, on_date) -> float:
    """The debit balance (Дт − Кт) of the accounts with the prefixes at the end of the day."""
    cond, values = _like(prefixes)
    dr = frappe.db.sql(f"""select coalesce(sum(amount), 0) from `tabLedger Entry` where organization = %s
                          and posting_date <= %s and ({cond.format(col='account_dr')})""",
                       [organization, getdate(on_date), *values])[0][0]
    cr = frappe.db.sql(f"""select coalesce(sum(amount), 0) from `tabLedger Entry` where organization = %s
                          and posting_date <= %s and ({cond.format(col='account_cr')})""",
                       [organization, getdate(on_date), *values])[0][0]
    return flt(dr) - flt(cr)


def opening(organization, prefixes, date_from) -> float:
    return balance(organization, prefixes, add_days(getdate(date_from), -1))


def turnover(organization, date_from, date_to, dr=None, cr=None) -> float:
    """The turnover Дт `dr` Кт `cr` (lists of prefixes; None — any) for the period."""
    sql, values = ["organization = %s and posting_date between %s and %s"], [organization, getdate(date_from), getdate(date_to)]
    for col, prefixes in (("account_dr", dr), ("account_cr", cr)):
        if prefixes:
            cond, more = _like(prefixes)
            sql.append(f"({cond.format(col=col)})")
            values += more
    return flt(frappe.db.sql(f"select coalesce(sum(amount), 0) from `tabLedger Entry` where {' and '.join(sql)}", values)[0][0])


def thousands(value) -> float:
    """Hryvnias -> thousands of hryvnias, whole (the financial statements)."""
    return float((Decimal(str(value or 0)) / 1000).quantize(Decimal(1), ROUND_HALF_UP))


def line(code, title, value, section="declaration", source=""):
    return {"line_code": str(code), "line_name": title, "value": value, "section": section, "source": source}


def check(code, text, ok, message="", warning=False):
    return {"check_code": code, "check_text": text, "result": PASSED if ok else (WARNING if warning else ERROR),
            "message": "" if ok else message, "row_ref": ""}


def employees_on(organization, on_date):
    """The employees of the organization working on the date (hired on or before, not dismissed before)."""
    on = getdate(on_date)
    return [e for e in frappe.get_all(
        "Employee", filters={"organization": organization, "hire_date": ["<=", on]},
        fields=["name", "individual", "employment_type", "dismissal_date", "position"])
        if not e.dismissal_date or getdate(e.dismissal_date) >= on]


def average_headcount(organization, date_from, date_to, main_only=True) -> float:
    """The average number of the staff employees: the sum of the headcounts of every day / the days (наказ № 286, simplified:
    every employee of the main place of work counts 1 for every calendar day he is employed)."""
    start, end = getdate(date_from), getdate(date_to)
    days = (end - start).days + 1
    total = 0
    filters = {"organization": organization, "hire_date": ["<=", end]}
    for e in frappe.get_all("Employee", filters=filters, fields=["hire_date", "dismissal_date", "employment_type"]):
        if main_only and e.employment_type not in (None, "", "main"):
            continue
        first = max(start, getdate(e.hire_date))
        last = min(end, getdate(e.dismissal_date)) if e.dismissal_date else end
        if last >= first:
            total += (last - first).days + 1
    return round(total / days, 0) if days else 0
