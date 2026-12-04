# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Provision Accrual: «При створенні», «При зміні», visibility of the columns, totals, the command «Заповнити» for the
doubtful debts (BUH-219).

Source of truth: docs/бухоблік/нарахування-резервів.md (Поведінка полів › Шапка, ТЧ; Підсумки документа; Алгоритми › А1).
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_create, totals
from beeone_app.ledger import provisions
from beeone_app.ledger.doctype.provision_accrual import provision_accrual as logic
from beeone_app.ledger.doctype.provision_settings.provision_settings_form import _user_organization

DOCTYPE = logic.DOCTYPE
TABLE = logic.TABLE
DOUBTFUL = logic.DOUBTFUL

# columns of the table visible for a kind (docs «ТЧ Рядки розрахунку»)
COLUMNS = {
    "doubtful_debts": ("counterparty", "contract", "settlement_document", "overdue_days"),
    "vacation": ("expense_account", "income_expense_item", "department"),
    "warranty": ("item_category",),
}
KIND_COLUMNS = {column for columns in COLUMNS.values() for column in columns}
EDITABLE_COLUMNS = {"percent"}


def column_visible(doc, column):
    """Whether a column of the table is shown for the kind of the document."""
    if column not in KIND_COLUMNS:
        return True
    return column in COLUMNS.get(doc.get("operation_kind") or DOUBTFUL, ())


def visibility(doc):
    return {f"{TABLE}.{column}": {"hidden": not column_visible(doc, column)} for column in sorted(KIND_COLUMNS)}


def read_only_fields(doc):
    columns = {"base_amount", "overdue_days", "amount", "counterparty", "contract", "settlement_document",
               "item_category", "expense_account", "income_expense_item", "department"} - EDITABLE_COLUMNS
    return {"name", "required_amount", "current_balance", "delta"} | {f"{TABLE}.{c}" for c in columns}


def _refill(doc):
    """The rows of the doubtful debts are calculated again for the date and the organization of the document."""
    if doc.get("operation_kind") == DOUBTFUL and doc.get("organization") and doc.get("posting_date"):
        doc.set(TABLE, [])
        for row in provisions.doubtful_rows(doc.organization, doc.posting_date):
            doc.append(TABLE, row)
    logic.recalc_totals(doc)


def _clear(doc):
    doc.set(TABLE, [])
    logic.recalc_totals(doc)


@choice(DOCTYPE, "organization", message="Організація «{значення}» недоступна для вибору")
def organization_choice(doc, row=None):
    """Organizations with the ledger on and with reserve settings (name of the settings = organization)."""
    from beeone_app.ledger.policy import organizations_with_ledger

    date = doc.get("posting_date") if hasattr(doc, "get") else None
    with_settings = set(frappe.get_all(provisions.SETTINGS, filters={"deletion_mark": 0}, pluck="name"))
    allowed = [name for name in organizations_with_ledger(date) if name in with_settings]
    return {"deletion_mark": 0, "name": ["in", allowed or [""]]}


@frappe.whitelist()
def kind_choices(organization=None, posting_date=None):
    """Kinds offered for `operation_kind`: those on in the settings (doubtful debts — by the accounting policy)."""
    if not organization:
        return []
    date = logic.month_end(posting_date or frappe.utils.nowdate())
    return [{"value": kind, "label": logic.kind_title(kind)} for kind in logic.enabled_kinds(organization, date)]


@on_create(DOCTYPE)
def on_create_provision_accrual(doc):
    doc.posting_date = logic.month_end(frappe.utils.nowdate())
    doc.organization = _user_organization() or None
    doc.operation_kind = DOUBTFUL


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    """The date goes to the last day of its month; the table is calculated again if it has rows."""
    if not doc.get("posting_date"):
        return
    doc.posting_date = logic.month_end(doc.posting_date)
    if doc.get(TABLE):
        _refill(doc)
    else:
        logic.recalc_totals(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    _clear(doc)


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    """The kind clears the table; the columns shown depend on the kind."""
    _clear(doc)
    return visibility(doc)


@on_change(DOCTYPE, f"{TABLE}.percent")
def on_change_percent(doc, row=None):
    if row is None:
        return
    logic.recalc_row(row)
    logic.recalc_totals(doc)


@totals(DOCTYPE)
def calc_provision_accrual_totals(doc):
    logic.recalc_totals(doc)


def _document(doc):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if isinstance(doc, dict):
        doc = frappe.get_doc(doc)
    return doc


@frappe.whitelist()
def fill_rows(doc):
    """«Заповнити» for the doubtful debts (A1); the other kinds are filled by their own algorithms."""
    doc = _document(doc)
    if doc.get("operation_kind") == DOUBTFUL:
        doc.posting_date = logic.month_end(doc.posting_date or frappe.utils.nowdate())
        _refill(doc)
    return doc
