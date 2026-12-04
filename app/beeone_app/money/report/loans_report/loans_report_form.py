# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Filter behaviour of the Loans Report form (GRO-347, FND-004, FND-007).

Source of truth: docs/гроші/звіт-кредити-і-позики.md, "Параметри і відбори" (Поведінка параметрів).
The filters are a pseudo-document `Loans Report`: organization, date_from, date_to, lender, loan,
loan_kind, open_only.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change

DOCTYPE = "Loans Report"

MESSAGE_FOREIGN_LOAN = "Кредит не належить вибраній організації або кредитору"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        setattr(doc, key, value)


def _loan_filters(doc):
    filters = {"deletion_mark": 0}
    for key in ("organization", "lender", "loan_kind"):
        if _get(doc, key):
            filters[key] = _get(doc, key)
    return filters


def _loan_names(doc):
    """Loans of the chosen organization and lender (all when empty), of the kind when given."""
    return frappe.get_all("Loan", filters=_loan_filters(doc), pluck="name")


@on_change(DOCTYPE, "lender")
def on_change_lender(doc, row=None):
    """Clears the loan that does not belong to the new lender."""
    name = _get(doc, "loan")
    lender = _get(doc, "lender")
    if not name or not lender:
        return
    if frappe.db.get_value("Loan", name, "lender") != lender:
        _set(doc, "loan", None)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """Clears the loan that does not belong to the new organization."""
    name = _get(doc, "loan")
    organization = _get(doc, "organization")
    if not name or not organization:
        return
    if frappe.db.get_value("Loan", name, "organization") != organization:
        _set(doc, "loan", None)


@on_change(DOCTYPE, "date_from")
def on_change_date_from(doc, row=None):
    """Changing the period does not touch the other parameters."""


@on_change(DOCTYPE, "date_to")
def on_change_date_to(doc, row=None):
    """Changing the period does not touch the other parameters."""


@choice(DOCTYPE, "loan", message=MESSAGE_FOREIGN_LOAN)
def choice_loan(doc, row=None):
    """Loans of the chosen organization and lender, not marked for deletion."""
    return {"name": ["in", _loan_names(doc) or [""]]}


@choice(DOCTYPE, "organization", message="Організація недоступна")
def choice_organization(doc, row=None):
    """Organizations available to the user (row level security applies to the Link search itself)."""
    return {}


def validate_loan(filters):
    """Server check of loan against organization and lender (call from execute)."""
    name = _get(filters, "loan")
    if not name:
        return filters
    row = frappe.db.get_value("Loan", name, ["organization", "lender"], as_dict=True)
    if not row:
        frappe.throw(MESSAGE_FOREIGN_LOAN)
    for key in ("organization", "lender"):
        if _get(filters, key) and row[key] != _get(filters, key):
            frappe.throw(MESSAGE_FOREIGN_LOAN)
    return filters
