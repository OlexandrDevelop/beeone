# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Cash Box form (KOM-081, FND-004).

Source of truth: docs/компанія/каси.md, "Поведінка полів › Шапка".
Checks on save are in cash_box.py (KOM-082); the cashier is not cleared when the organization changes.
"""

import frappe

from beeone_app.company.settings import get_setting
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_copy, on_create

DOCTYPE = "Cash Box"
COPY_KEPT = ("organization", "currency", "cashier", "cash_limit", "comment")


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def single_organization():
    """The only organization not marked for deletion, else None."""
    found = frappe.get_all(
        "Organization", filters={"deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True
    )
    return found[0] if len(found) == 1 else None


def default_organization():
    """The main organization of the user (User Default), else the only organization, else None."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or single_organization()


@on_create(DOCTYPE)
def on_create_cash_box(doc):
    doc.organization = default_organization()
    doc.currency = get_setting("accounting_currency") or None
    doc.cash_limit = 0
    doc.deletion_mark = 0


@on_copy(DOCTYPE)
def on_copy_cash_box(doc, source):
    doc.code = None
    doc.title = (_get(source, "title") or "") + " (копія)"
    for field in COPY_KEPT:
        doc.set(field, _get(source, field))
    doc.deletion_mark = 0


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "currency", message="Валюта „{значення}“ не підходить для каси")
def currency_choice(doc, row=None):
    from beeone_app.company.settings import is_enabled

    if not is_enabled("use_multi_currency"):
        return {"name": get_setting("accounting_currency") or ""}
    return {"deletion_mark": 0}


@choice(DOCTYPE, "cashier", message="Співробітник „{значення}“ не підходить для каси")
def cashier_choice(doc, row=None):
    """Employees of the cash box organization, not dismissed or dismissed later than today."""
    rows = frappe.get_all(
        "Employee",
        filters={"organization": _get(doc, "organization") or ""},
        fields=["name", "dismissal_date"],
        ignore_permissions=True,
    )
    today = frappe.utils.getdate()
    names = [r.name for r in rows if not (r.dismissal_date and frappe.utils.getdate(r.dismissal_date) <= today)]
    return {"name": ["in", names or [""]]}
