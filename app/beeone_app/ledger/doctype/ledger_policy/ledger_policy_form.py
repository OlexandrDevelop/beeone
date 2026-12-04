# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-040: Ledger Policy form behaviour — organization, period, ledger_enabled, defaults.

Source: docs/бухоблік/параметри-бухобліку.md (Форма запису).
"""

import frappe
from frappe.utils import add_months, get_first_day, getdate, today

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Ledger Policy"
LEGAL_ENTITY = "legal_entity"
FOP = "individual_entrepreneur"

# genitive month names for the reposting hint
MONTHS_GENITIVE = (
    "січня", "лютого", "березня", "квітня", "травня", "червня",
    "липня", "серпня", "вересня", "жовтня", "листопада", "грудня",
)
HINT_TEXT = "Документи організації, проведені з {month}, сформують проводки після перепроведення. Перепровести зараз?"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _user_organization():
    """The main organization of the user (User Default), the constant default_organization is the fallback."""
    from beeone_app.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _enabled_for(organization):
    """ledger_enabled by the kind of the person: legal entity — 1, individual entrepreneur — 0."""
    kind = frappe.db.get_value("Organization", organization, "legal_entity_kind") if organization else None
    return 0 if kind == FOP else 1


def _month_start(value=None):
    return get_first_day(getdate(value) if value else getdate(today()))


@on_create(DOCTYPE)
def on_create_policy(doc):
    # the list filter or the organization card the form is opened from, else the user's main organization
    organization = _context(doc).get("organization") or _user_organization()
    doc.organization = organization or None
    doc.period = _month_start()
    doc.ledger_enabled = _enabled_for(doc.organization)
    doc.statement_form = "small"
    doc.result_closing_period = "month"


@on_copy(DOCTYPE)
def on_copy_policy(doc, source):
    period = _get(source, "period")
    doc.period = _month_start(add_months(getdate(period), 1)) if period else _month_start()
    doc.ledger_enabled = _enabled_for(_get(doc, "organization") or _get(source, "organization"))


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = _get(doc, "organization")
    if not organization:
        return
    doc.ledger_enabled = _enabled_for(organization)
    period = _get(doc, "period")
    if period and frappe.db.exists(
        DOCTYPE,
        {"organization": organization, "period": _month_start(period), "name": ["!=", _get(doc, "name") or ""]},
    ):
        doc.period = _month_start()


@on_change(DOCTYPE, "period")
def on_change_period(doc, row=None):
    period = _get(doc, "period")
    if period:
        doc.period = _month_start(period)


def _allowed_organizations():
    """The organizations the session user may use (RLS, User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    filters = {"deletion_mark": 0}
    allowed = _allowed_organizations()
    if allowed is not None:
        filters["name"] = ["in", allowed or [""]]
    return filters


@frappe.whitelist()
def repost_hint(doc):
    """The hint shown after saving a policy with ledger_enabled and the selection for the batch reposting."""
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    start = _month_start(_get(doc, "period"))
    month = f"{MONTHS_GENITIVE[start.month - 1]} {start.year}"
    return {
        "text": frappe._(HINT_TEXT).format(month=month),
        "filters": {"organization": _get(doc, "organization"), "from": str(start)},
    }
