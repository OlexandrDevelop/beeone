# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Loan Interest Accrual: defaults, field reactions, the A1 monthly interest and the «Заповнити» command (GRO-341).

Source of truth: docs/гроші/нарахування-відсотків-за-кредитами.md (Поведінка полів; Підсумки документа; А1).
"""

import calendar

import frappe
from frappe.utils import add_months, flt, get_first_day, get_last_day, getdate, nowdate

from beeone_app.core import forms
from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals
from beeone_app.money.loans import daily_principal

DOCTYPE = "Loan Interest Accrual"
ROWS = "loans"
INTEREST_ITEM = "loan_interest"
MAIN_BUSINESS_LINE = "main_activity"
POSTING_TIME = "23:59:00"
CLEAR_QUESTION = "Рядки буде очищено. Продовжити?"


def _get(doc, field, default=None):
    value = doc.get(field, default) if hasattr(doc, "get") else getattr(doc, field, default)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def _rows(doc):
    return _get(doc, ROWS, []) or []


def _predefined(doctype, predefined_id):
    if not frappe.db.table_exists(doctype):
        return None
    return frappe.db.get_value(doctype, {"predefined_id": predefined_id})


def _main_organization():
    from beeone_app.company.doctype.bank_account.bank_account_form import main_organization

    return main_organization()


def month_end(day):
    return get_last_day(getdate(day))


# ---------------------------------------------------------------- A1


def month_interest(loan, day):
    """A1 (actual/actual): (amount_currency, average_balance) of the loan for the month of `day`."""
    first, last = get_first_day(getdate(day)), month_end(day)
    balances = [balance for _day, balance in daily_principal(loan, first, last)]
    total = sum(balances)
    rate = flt(frappe.db.get_value("Loan", loan, "annual_rate"))
    days_in_year = 366 if calendar.isleap(last.year) else 365
    interest = round(total * rate / 100 / days_in_year, 2)
    average = round(total / last.day, 2) if balances else 0.0
    return interest, average


def get_rate(currency, day):
    """(rate, multiplicity) of the NBU on the date; the accounting currency is 1/1; None when no rate."""
    from beeone_app.company.currency_rates import get_rate as rate_on

    found = rate_on(currency, day)
    if not found:
        return None
    return flt(found["rate"]), int(found["multiplicity"] or 1)


def to_uah(doc, row):
    """`amount = round(amount_currency × rate / multiplicity, 2)`; a UAH loan is not recalculated."""
    amount = flt(_get(row, "amount_currency"))
    loan = _get(row, "loan")
    currency = frappe.db.get_value("Loan", loan, "currency") if loan else None
    from beeone_app.company.settings import get_setting

    if not currency or currency == get_setting("accounting_currency"):
        return round(amount, 2)
    found = get_rate(currency, _get(doc, "posting_date") or nowdate())
    if not found:
        return 0.0
    rate, multiplicity = found
    return round(amount * rate / multiplicity, 2)


def recalc_amount(doc, row):
    _set(row, "amount", to_uah(doc, row))


def calc_row(doc, row):
    """`loan` -> rate of the loan, A1, amount in UAH."""
    loan = _get(row, "loan")
    if not loan or not _get(doc, "posting_date"):
        _set(row, "annual_rate", 0)
        _set(row, "average_balance", 0)
        _set(row, "amount_currency", 0)
        _set(row, "amount", 0)
        return
    _set(row, "annual_rate", flt(frappe.db.get_value("Loan", loan, "annual_rate")))
    interest, average = month_interest(loan, _get(doc, "posting_date"))
    _set(row, "average_balance", average)
    _set(row, "amount_currency", interest)
    recalc_amount(doc, row)


def recalc_rows(doc):
    """The date changed: every row is calculated again by A1."""
    for row in _rows(doc):
        calc_row(doc, row)
    calc_total(doc)


def calc_total(doc):
    _set(doc, "total_amount", round(sum(flt(_get(r, "amount")) for r in _rows(doc)), 2))


@totals(DOCTYPE)
def totals_accrual(doc):
    calc_total(doc)


# ---------------------------------------------------------------- defaults


@on_create(DOCTYPE)
def on_create_accrual(doc):
    _set(doc, "posting_date", month_end(nowdate()))
    _set(doc, "posting_time", POSTING_TIME)
    _set(doc, "organization", _main_organization())
    _set(doc, "income_expense_item", _predefined("Income Expense Item", INTEREST_ITEM))
    _set(doc, "business_line", _predefined("Business Line", MAIN_BUSINESS_LINE))


@on_copy(DOCTYPE)
def on_copy_accrual(doc, source):
    """The last day of the month after the date of the original."""
    original = _get(source, "posting_date") or _get(doc, "posting_date") or nowdate()
    _set(doc, "posting_date", month_end(add_months(getdate(original), 1)))
    _set(doc, "posting_time", POSTING_TIME)
    recalc_rows(doc)


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    """The date snaps to the last day of its month; the rows are recalculated."""
    if _get(doc, "posting_date"):
        _set(doc, "posting_date", month_end(_get(doc, "posting_date")))
        _set(doc, "posting_time", POSTING_TIME)
    recalc_rows(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    if _rows(doc):
        confirm(CLEAR_QUESTION)
        _set(doc, ROWS, [])
    calc_total(doc)


@on_change(DOCTYPE, "loans.loan")
def on_change_loan(doc, row=None):
    if row is None:
        return
    calc_row(doc, row)
    calc_total(doc)


@on_change(DOCTYPE, "loans.amount_currency")
def on_change_amount_currency(doc, row=None):
    if row is None:
        return
    recalc_amount(doc, row)
    calc_total(doc)


# ---------------------------------------------------------------- command «Заповнити»


def accrued_loans(organization, day, exclude=None):
    """Loans with a posted accrual in the month of `day`."""
    filters = {"docstatus": 1, "posting_date": ["between", [get_first_day(getdate(day)), month_end(day)]]}
    if organization:
        filters["organization"] = organization
    if exclude:
        filters["name"] = ["!=", exclude]
    names = frappe.get_all(DOCTYPE, filters=filters, pluck="name", ignore_permissions=True)
    if not names:
        return set()
    return set(frappe.get_all("Loan Interest Accrual Row", filters={"parent": ["in", names]}, pluck="loan", ignore_permissions=True))


def loans_to_fill(doc):
    """Loans of the organization with a non-zero principal during the month and a rate > 0, not yet accrued."""
    day = getdate(_get(doc, "posting_date") or nowdate())
    first, last = get_first_day(day), month_end(day)
    done = accrued_loans(_get(doc, "organization"), day, _get(doc, "name"))
    filters = {"deletion_mark": 0, "annual_rate": [">", 0]}
    if _get(doc, "organization"):
        filters["organization"] = _get(doc, "organization")
    result = []
    for loan in frappe.get_all("Loan", filters=filters, pluck="name", order_by="name", ignore_permissions=True):
        if loan in done:
            continue
        if any(balance for _d, balance in daily_principal(loan, first, last)):
            result.append(loan)
    return result


def fill_loans(doc, confirmed=None):
    """Command «Заповнити»: the rows are rebuilt from the loans that need an accrual for the month."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if not isinstance(doc, frappe.model.document.Document):
        doc = frappe.get_doc(doc)
    if isinstance(confirmed, str):
        confirmed = frappe.parse_json(confirmed)
    previous = forms._CONFIRMED_CONTEXT
    forms._CONFIRMED_CONTEXT = confirmed or []
    try:
        if doc.get(ROWS):
            forms.confirm("Таблицю буде перезаповнено. Продовжити?", key="refill_loans")
    finally:
        forms._CONFIRMED_CONTEXT = previous
    doc.set(ROWS, [])
    for loan in loans_to_fill(doc):
        doc.append(ROWS, {"loan": loan})
    for number, row in enumerate(doc.get(ROWS), 1):
        row.idx = number
        calc_row(doc, row)
    calc_total(doc)
    return doc


fill_loans = frappe.whitelist()(fill_loans)


# ---------------------------------------------------------------- choices (GRO-342)


@choice(DOCTYPE, "loans.loan", message="Кредит «{значення}» не належить організації документа")
def choose_loan(doc, row=None):
    """Loans of the organization of the document (not marked for deletion: added by the platform)."""
    organization = _get(doc, "organization")
    return {"organization": organization} if organization else {}


@choice(DOCTYPE, "income_expense_item", message="Стаття «{значення}» не є статтею витрат")
def choose_income_expense_item(doc, row=None):
    return {"item_kind": "expense"}
