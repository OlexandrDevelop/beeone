# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-131: Accounting Policy form behaviour — filling of a new record, copying, organization.

Source: docs/компанія/облікова-політика.md (Форма запису).
Date normalisation, uniqueness and the closed period are KOM-132; tax system behaviour is KOM-133.
"""

import frappe
from frappe.utils import add_months, get_first_day, getdate, today

from hivefirm.company.policy import RESOURCES, date_text, first_of_month, values_for_new_record
from hivefirm.core.choice import choice
from hivefirm.core.forms import on_change, on_copy, on_create

DOCTYPE = "Accounting Policy"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _is_saved(doc):
    name = _get(doc, "name")
    return bool(name) and bool(frappe.db.exists(DOCTYPE, name))


def _month_start(value=None):
    return get_first_day(getdate(value) if value else getdate(today()))


def _user_organization():
    """The main organization of the user (User Default), the constant default_organization is the fallback."""
    from hivefirm.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _set_resources(doc, values):
    for field in RESOURCES:
        doc.set(field, values.get(field))


@on_create(DOCTYPE)
def on_create_policy(doc):
    # the list filter or the organization card the form is opened from, else the user's main organization
    organization = _context(doc).get("organization") or _user_organization()
    doc.organization = organization or None
    doc.valid_from = _month_start()
    _set_resources(doc, values_for_new_record(doc.organization))
    doc.comment = None


@on_copy(DOCTYPE)
def on_copy_policy(doc, source):
    valid_from = _get(source, "valid_from")
    doc.valid_from = _month_start(add_months(getdate(valid_from), 1)) if valid_from else _month_start()
    doc.organization = _get(source, "organization")
    _set_resources(doc, {field: _get(source, field) for field in RESOURCES})
    doc.comment = None


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = _get(doc, "organization")
    if not organization:
        return
    # valid_from stays
    _set_resources(doc, values_for_new_record(organization))


@on_change(DOCTYPE, "valid_from")
def on_change_valid_from(doc, row=None):
    value = _get(doc, "valid_from")
    if not value:
        return
    start = first_of_month(value)
    if start != getdate(value):
        doc.valid_from = start
        frappe.msgprint(
            frappe._("Облікова політика діє з початку місяця: дату змінено на {0}").format(date_text(start)),
            indicator="orange",
        )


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


def field_state(doc, field):
    """Availability of a form field: {"read_only": bool, "hidden": bool}."""
    read_only = hidden = False
    if field == "organization":
        from hivefirm.company.settings import is_enabled

        hidden = not is_enabled("use_multiple_organizations")
        read_only = _is_saved(doc)
    elif field == "valid_from":
        read_only = _is_saved(doc)
    return {"read_only": read_only, "hidden": hidden}


def read_only_fields(doc):
    return ["organization", "valid_from"] if _is_saved(doc) else []


@frappe.whitelist()
def organization_visible():
    """Whether the organization field is shown (use_multiple_organizations)."""
    from hivefirm.company.settings import is_enabled

    return 1 if is_enabled("use_multiple_organizations") else 0
