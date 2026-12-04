# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Print Form Setting form (KOM-172, FND-004).

Source of truth: docs/компанія/друковані-форми.md, "Поведінка полів › Print Form Setting".
Checks on save are KOM-173; the "Print" menu and batch printing are KOM-174…KOM-176.
"""

import frappe

from beeone_app.company.doctype.print_form_setting.print_form_setting import (
    ADMIN_ROLE,
    signature_available,
    standard_format,
)
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Print Form Setting"
CHILD = "batch_formats"
LANGUAGES = ("uk", "en")
WARNING_SIGNATURE = "Не завантажено підпис/печатку організації"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if hasattr(doc, "set"):
        doc.set(key, value)
    else:
        setattr(doc, key, value)


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _is_admin(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or ADMIN_ROLE in frappe.get_roles(user)


def _organization(doc):
    organization = _get(doc, "organization") or (_context(doc).get("filters") or {}).get("organization")
    if organization:
        return organization
    organization = frappe.defaults.get_user_default("organization")
    if organization:
        return organization
    found = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True)
    return found[0] if len(found) == 1 else None


@on_create(DOCTYPE)
def on_create_print_form_setting(doc):
    """The own record of the current user; the administrator may clear user for a general one."""
    context = _context(doc)
    filters = context.get("filters") or {}
    _set(doc, "user", frappe.session.user)
    _set(doc, "ref_doctype", filters.get("ref_doctype") or context.get("ref_doctype"))
    _set(doc, "default_print_format", standard_format(_get(doc, "ref_doctype")))
    _set(doc, "copies", 1)
    _set(doc, "with_signature", 1 if signature_available(_organization(doc)) else 0)
    _set(doc, "print_language", None)


@on_copy(DOCTYPE)
def on_copy_print_form_setting(doc, source):
    """user is empty (the pair must stay unique); ref_doctype comes from the original."""
    _set(doc, "user", None)
    _set(doc, "ref_doctype", _get(source, "ref_doctype"))


@on_change(DOCTYPE, "ref_doctype")
def on_change_ref_doctype(doc, row=None):
    _set(doc, "default_print_format", None)
    _set(doc, CHILD, [])
    _set(doc, "default_print_format", standard_format(_get(doc, "ref_doctype")))


@on_change(DOCTYPE, "user")
def on_change_user(doc, row=None):
    """Changes whose setting it is; the record name (user:doctype) is recalculated on save (autoname)."""
    user = _get(doc, "user")
    if user and not _is_admin() and user != frappe.session.user:
        _set(doc, "user", frappe.session.user)


@on_change(DOCTYPE, "default_print_format")
def on_change_default_print_format(doc, row=None):
    """No recalculation: the "Print" menu opens this form first (KOM-174)."""


@on_change(DOCTYPE, "with_signature")
def on_change_with_signature(doc, row=None):
    if _get(doc, "with_signature") and not signature_available(_organization(doc)):
        frappe.msgprint(frappe._(WARNING_SIGNATURE), indicator="orange")


def new_row_defaults(row=None):
    """New row of batch_formats: empty form, one copy."""
    return {"print_format": None, "copies": 1}


def read_only_fields(doc):
    """ref_doctype after creation."""
    name = _get(doc, "name")
    if name and not _get(doc, "__islocal") and not _get(doc, "__unsaved_new"):
        return ["ref_doctype"]
    return []


def visible_fields(doc) -> set:
    shown = {"user", "ref_doctype", "default_print_format", "with_signature", "copies",
             "batch_section", "batch_formats"}
    if frappe.db.count("Language", {"enabled": 1}) > 1:
        shown.add("print_language")
    return shown


def _format_filters(doc, taken=()):
    filters = {"doc_type": _get(doc, "ref_doctype") or "", "disabled": 0}
    if taken:
        filters["name"] = ["not in", list(taken)]
    return filters


@choice(DOCTYPE, "user")
def user_choice(doc, row=None):
    return {"enabled": 1}


@choice(DOCTYPE, "ref_doctype")
def ref_doctype_choice(doc, row=None):
    names = frappe.get_all("Print Format", pluck="doc_type", distinct=True)
    return {"name": ["in", [n for n in names if n] or [""]]}


@choice(DOCTYPE, "default_print_format")
def default_print_format_choice(doc, row=None):
    return _format_filters(doc)


@choice(DOCTYPE, "batch_formats.print_format")
def batch_print_format_choice(doc, row=None):
    own = _get(row, "print_format") if row is not None else None
    taken = [_get(r, "print_format") for r in (_get(doc, CHILD, []) or [])
             if _get(r, "print_format") and _get(r, "print_format") != own]
    return _format_filters(doc, taken)


@choice(DOCTYPE, "print_language")
def print_language_choice(doc, row=None):
    return {"name": ["in", list(LANGUAGES)]}
