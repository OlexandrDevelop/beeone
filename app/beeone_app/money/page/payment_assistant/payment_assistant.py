# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payment Assistant page: parameters and the «До сплати» table (docs/гроші/помічник-оплати.md, GRO-355).

The list (A1, GRO-356) is built in beeone_app/money/payment_assistant.py; the creation of payment orders (A2, GRO-357) is `create_orders` below.
"""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import add_days, getdate, today

ALLOWED_ROLES = {"Administrator", "Бухгалтер", "Касир"}
SOURCES = ("suppliers", "taxes", "approved_requests")
SOURCE_LABELS = {"suppliers": "Постачальники", "taxes": "Податки і внески", "approved_requests": "Погоджені заявки"}
DAYS_AHEAD = 7

PARAMETERS = [
    {"fieldname": "organization", "label": "Організація", "fieldtype": "Link", "options": "Organization", "reqd": 1},
    {"fieldname": "due_date", "label": "Сплатити до", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "bank_account", "label": "Банківський рахунок", "fieldtype": "Link", "options": "Bank Account", "reqd": 1},
    {"fieldname": "sources", "label": "Джерела", "fieldtype": "MultiCheck", "reqd": 1},
]

COLUMNS = [
    {"fieldname": "selected", "label": "Позначка", "fieldtype": "Check", "editable": 1},
    {"fieldname": "source", "label": "Джерело", "fieldtype": "Data", "editable": 0},
    {"fieldname": "recipient", "label": "Одержувач", "fieldtype": "Data", "editable": 0},
    {"fieldname": "basis", "label": "Підстава", "fieldtype": "Data", "editable": 0},
    {"fieldname": "due", "label": "Строк сплати", "fieldtype": "Date", "editable": 0},
    {"fieldname": "debt", "label": "Борг", "fieldtype": "Currency", "precision": 2, "editable": 0},
    {"fieldname": "in_orders", "label": "Уже в дорученнях", "fieldtype": "Currency", "precision": 2, "editable": 0},
    {"fieldname": "to_pay", "label": "До сплати", "fieldtype": "Currency", "precision": 2, "editable": 1},
    {"fieldname": "overdue", "label": "Прострочено", "fieldtype": "Check", "editable": 0},
]


def check_access(user=None):
    user = user or frappe.session.user
    if user != "Administrator" and not ALLOWED_ROLES.intersection(frappe.get_roles(user)):
        frappe.throw(_("Недостатньо прав для відкриття сторінки"), frappe.PermissionError)


def allowed_organizations(user=None):
    from beeone_app.company.dashboard.params import allowed_organizations as allowed

    return allowed(user)


def check_organization(organization, user=None):
    """RLS on the server, at execution: the organization must be available to the user."""
    if not organization:
        frappe.throw(_("Вкажіть організацію"))
    if organization not in allowed_organizations(user):
        frappe.throw(_("Організація «{0}» недоступна користувачу").format(organization), frappe.PermissionError)


def default_organization():
    from beeone_app.company.doctype.bank_account.bank_account_form import main_organization

    organization = main_organization()
    if organization and organization in allowed_organizations():
        return organization
    allowed = allowed_organizations()
    return allowed[0] if len(allowed) == 1 else None


def uah_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency") or "UAH"


def account_filters(organization):
    """Open bank accounts of the organization in hryvnia."""
    return {
        "owner_type": "organization",
        "owner": organization,
        "currency": uah_currency(),
        "is_closed": 0,
        "deletion_mark": 0,
    }


def main_account(organization):
    """The main bank account of the organization when it is in hryvnia and open, else the only such account."""
    if not organization:
        return None
    accounts = frappe.get_all("Bank Account", filters=account_filters(organization), pluck="name", order_by="name")
    main = frappe.db.get_value("Organization", organization, "main_bank_account")
    if main in accounts:
        return main
    return accounts[0] if len(accounts) == 1 else None


def default_sources():
    return list(SOURCES)


def validate_due_date(due_date):
    if not due_date:
        frappe.throw(_("Вкажіть дату, до якої сплатити"))
    if getdate(due_date) < getdate(today()):
        frappe.throw(_("Дата сплати не може бути раніше сьогодні"))


def validate_sources(sources):
    chosen = [s for s in (sources or []) if s in SOURCES]
    if not chosen:
        frappe.throw(_("Виберіть хоча б одне джерело"))
    return chosen


def validate_bank_account(organization, bank_account):
    if not bank_account:
        frappe.throw(_("Вкажіть банківський рахунок"))
    if bank_account not in frappe.get_all("Bank Account", filters=account_filters(organization), pluck="name"):
        frappe.throw(_("Банківський рахунок «{0}» не є гривневим рахунком організації").format(bank_account))


def validate_params(params):
    """Server-side check of the parameters at execution; returns them normalized."""
    params = frappe._dict(params or {})
    check_organization(params.organization)
    validate_due_date(params.due_date)
    validate_bank_account(params.organization, params.bank_account)
    params.sources = validate_sources(params.sources)
    return params


def account_balance(bank_account):
    """Balance of the bank account in its currency at the end of today (register «Cash Balance»)."""
    if not bank_account:
        return Decimal(0)
    organization = frappe.db.get_value("Bank Account", bank_account, "owner")
    from beeone_app.money.queries import cash_balance_at

    rows = cash_balance_at(organization, cash_account=bank_account, cash_kind="bank")
    return sum((row["amount_currency"] for row in rows), Decimal(0))


def after_payments(balance, rows):
    """Balance minus the sum of `to_pay` of the selected rows."""
    total = sum((Decimal(str(r.get("to_pay") or 0)) for r in rows or [] if r.get("selected")), Decimal(0))
    return Decimal(str(balance or 0)) - total


def is_overdue(due, on=None):
    return bool(due) and getdate(due) < getdate(on or today())


@frappe.whitelist()
def get_layout() -> dict:
    """Static structure of the page; reads and writes nothing."""
    check_access()
    from beeone_app.company.settings import show_organization_field

    return {
        "parameters": [dict(p) for p in PARAMETERS],
        "sources": [{"value": s, "label": SOURCE_LABELS[s]} for s in SOURCES],
        "columns": [dict(c) for c in COLUMNS],
        "show_organization": bool(show_organization_field()) and len(allowed_organizations()) > 1,
        "buttons": [{"action": "create_orders", "label": "Створити платіжні доручення"}],
    }


@frappe.whitelist()
def get_defaults() -> dict:
    check_access()
    organization = default_organization()
    return {
        "organization": organization,
        "due_date": str(add_days(today(), DAYS_AHEAD)),
        "bank_account": main_account(organization),
        "sources": default_sources(),
    }


@frappe.whitelist()
def on_organization_change(organization=None) -> dict:
    """A change of the organization: `bank_account` = the main account of the new organization."""
    check_access()
    check_organization(organization)
    return {"bank_account": main_account(organization)}


@frappe.whitelist()
def get_account_filters(organization=None) -> dict:
    check_access()
    check_organization(organization)
    return account_filters(organization)


@frappe.whitelist()
def get_balance(organization=None, bank_account=None) -> dict:
    check_access()
    check_organization(organization)
    validate_bank_account(organization, bank_account)
    return {"balance": float(account_balance(bank_account))}


@frappe.whitelist()
def get_totals(organization=None, bank_account=None, rows=None) -> dict:
    """«Залишок на рахунку» and «Після платежів» under the table."""
    check_access()
    check_organization(organization)
    validate_bank_account(organization, bank_account)
    rows = frappe.parse_json(rows) if isinstance(rows, str) else rows
    balance = account_balance(bank_account)
    return {"balance": float(balance), "after_payments": float(after_payments(balance, rows))}


@frappe.whitelist()
def get_rows(params=None) -> dict:
    """Validate the parameters on the server and build the list «До сплати» (A1)."""
    check_access()
    params = validate_params(frappe.parse_json(params) if isinstance(params, str) else params)
    from beeone_app.money.payment_assistant import build_list

    return {"rows": build_list(params.organization, params.due_date, params.sources), "sources": params.sources}


@frappe.whitelist()
def create_orders(params=None, rows=None) -> dict:
    """A2: one payment order «Підготовлено» for each selected row; the failed rows go to the error journal."""
    check_access()
    params = validate_params(frappe.parse_json(params) if isinstance(params, str) else params)
    rows = frappe.parse_json(rows) if isinstance(rows, str) else rows
    from beeone_app.money.payment_assistant import create_orders as create

    result = create(params.organization, params.bank_account, rows)
    lines = [result["message"], *result["warnings"], *(f"{e['row']}. {e['basis']}: {e['error']}" for e in result["errors"])]
    frappe.msgprint("<br>".join(lines), title=_("Помічник оплати"), indicator="orange" if result["errors"] else "green")
    return result
