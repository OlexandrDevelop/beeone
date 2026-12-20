# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""KOM-131: Accounting Policy form behaviour — filling of a new record, copying, organization.

Source: docs/компанія/облікова-політика.md (Форма запису).
Date normalisation, uniqueness and the closed period are KOM-132; tax system behaviour is KOM-133.
"""

import frappe
from frappe.utils import add_months, get_first_day, getdate, today

from beeone_app.company.policy import (
    DEFAULT_EP3_RATES,
    RATE_SYSTEM,
    RESOURCES,
    SOLE_PROPRIETOR,
    VAT_LOCKED_SYSTEMS,
    allowed_tax_systems,
    date_text,
    first_closed_month,
    default_single_tax_rate,
    first_of_month,
    values_for_new_record,
    vat_registration_warning,
)
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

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
    from beeone_app.company.settings import get_setting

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
    _fill_single_tax_rate(doc)
    doc.comment = None


@on_copy(DOCTYPE)
def on_copy_policy(doc, source):
    valid_from = _get(source, "valid_from")
    doc.valid_from = _month_start(add_months(getdate(valid_from), 1)) if valid_from else _month_start()
    doc.organization = _get(source, "organization")
    _set_resources(doc, {field: _get(source, field) for field in RESOURCES})
    doc.comment = None


def _fill_single_tax_rate(doc):
    """Group 3 gets the register default rate when it has none; any other group has no rate."""
    if _get(doc, "tax_system") != RATE_SYSTEM:
        doc.single_tax_rate = None
    elif not _get(doc, "single_tax_rate"):
        doc.single_tax_rate = default_single_tax_rate(_get(doc, "organization"), _get(doc, "vat_payer"), _get(doc, "valid_from"))


@on_change(DOCTYPE, "tax_system")
def on_change_tax_system(doc, row=None):
    system = _get(doc, "tax_system")
    if system in VAT_LOCKED_SYSTEMS:
        doc.vat_payer = 0
    if system == RATE_SYSTEM:
        doc.single_tax_rate = default_single_tax_rate(
            _get(doc, "organization"), _get(doc, "vat_payer"), _get(doc, "valid_from")
        )
    else:
        doc.single_tax_rate = None
    _warn_vat_registration(doc)


def _warn_vat_registration(doc):
    """T-3040: the non-payer of VAT on the general system over the limit of art. 181.1 gets the warning."""
    warning = vat_registration_warning(_get(doc, "organization"), _get(doc, "vat_payer"), _get(doc, "valid_from"),
                                       _get(doc, "tax_system"))
    if warning:
        frappe.msgprint(warning, indicator="orange")


@on_change(DOCTYPE, "vat_payer")
def on_change_vat_payer(doc, row=None):
    """KOM-135: group 3 rate follows the VAT payer flag unless it was entered by hand; the return periodicity follows it."""
    payer = 1 if _get(doc, "vat_payer") else 0
    if _get(doc, "tax_system") == RATE_SYSTEM:
        rate = _get(doc, "single_tax_rate")
        if rate in (None, 0) or float(rate) in (float(value) for value in DEFAULT_EP3_RATES.values()):
            doc.single_tax_rate = default_single_tax_rate(
                _get(doc, "organization"), payer, _get(doc, "valid_from")
            )
    if payer:
        if not _get(doc, "vat_return_periodicity"):
            doc.vat_return_periodicity = "month"
    else:
        doc.vat_return_periodicity = None
    _warn_vat_registration(doc)


@on_change(DOCTYPE, "ssc_self_payer")
def on_change_ssc_self_payer(doc, row=None):
    """KOM-137: the SSC base follows the payer flag: the minimum contribution by default, cleared for a non-payer."""
    if _get(doc, "ssc_self_payer"):
        if not _get(doc, "ssc_base_kind"):
            doc.ssc_base_kind = "minimum"
    else:
        doc.ssc_base_kind = None


@on_change(DOCTYPE, "cost_method")
def on_change_cost_method(doc, row=None):
    valid_from = _get(doc, "valid_from")
    if not valid_from:
        return
    frappe.msgprint(
        frappe._("Зміна методу діє з {0}. Закриття наступних місяців виконується за новим методом").format(
            date_text(valid_from)
        ),
        indicator="orange",
    )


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


@frappe.whitelist()
def tax_system_options(organization=None):
    """Tax systems offered for the organization: groups 1 and 2 are not offered to a legal entity (KOM-134)."""
    kind = frappe.db.get_value("Organization", organization, "legal_entity_kind") if organization else None
    return allowed_tax_systems(kind)


def _entity_kind(doc):
    organization = _get(doc, "organization")
    return frappe.db.get_value("Organization", organization, "legal_entity_kind") if organization else None


def field_state(doc, field):
    """Availability of a form field: {"read_only": bool, "hidden": bool}."""
    read_only = hidden = False
    if field == "organization":
        from beeone_app.company.settings import is_enabled

        hidden = not is_enabled("use_multiple_organizations")
        read_only = _is_saved(doc)
    elif field == "valid_from":
        read_only = _is_saved(doc)
    elif field == "single_tax_rate":
        hidden = _get(doc, "tax_system") != RATE_SYSTEM
    elif field == "cost_method":
        read_only = bool(_get(doc, "organization") and _get(doc, "valid_from")) and bool(
            first_closed_month(_get(doc, "organization"), _get(doc, "valid_from"))
        )
    elif field == "vat_payer":
        read_only = _get(doc, "tax_system") in VAT_LOCKED_SYSTEMS
    elif field == "cash_basis_income_expense":
        from beeone_app.company.settings import is_enabled

        hidden = not is_enabled("use_cash_basis_reporting")
    elif field == "vat_return_periodicity":
        hidden = not _get(doc, "vat_payer")
    elif field == "ssc_self_payer":
        hidden = _entity_kind(doc) != SOLE_PROPRIETOR
    elif field == "ssc_base_kind":
        hidden = not _get(doc, "ssc_self_payer")
    elif field == "create_bad_debt_reserve":
        from beeone_app.ledger.policy import ledger_enabled_on

        hidden = not (
            _get(doc, "organization") and ledger_enabled_on(_get(doc, "organization"), _get(doc, "valid_from") or today())
        )
    return {"read_only": read_only, "hidden": hidden}


def read_only_fields(doc):
    return ["organization", "valid_from"] if _is_saved(doc) else []


@frappe.whitelist()
def organization_visible():
    """Whether the organization field is shown (use_multiple_organizations)."""
    from beeone_app.company.settings import is_enabled

    return 1 if is_enabled("use_multiple_organizations") else 0
