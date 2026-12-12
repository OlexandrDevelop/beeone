# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Leased Asset Receipt: reactions and choices of the header (MAI-020).

Source of truth: docs/майно/отримання-в-оренду.md (section «Поведінка полів › Шапка»).
"""

import frappe
from frappe.utils import flt

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Leased Asset Receipt"
FINANCE = "finance"


def _get(doc, field, default=None):
    value = doc.get(field, default) if hasattr(doc, "get") else getattr(doc, field, default)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def _user_organization():
    """The main organization of the user, otherwise the only one (default_organization)."""
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import single_value

    return single_value("organization")


def lease_values(lease) -> dict:
    """`operation_kind`, `amount` and `vat_amount` of a lease (empty values without lease)."""
    if not lease:
        return {"operation_kind": None, "amount": 0, "vat_amount": 0}
    agreement = frappe.get_doc("Lease Agreement", lease)
    if agreement.lease_kind != FINANCE:
        return {"operation_kind": agreement.lease_kind, "amount": flt(agreement.off_balance_value, 2), "vat_amount": 0}
    # the base of VAT is the value of the object; the interest is outside it (Tax Code, art. 196.1.7; T-2824)
    base = flt(agreement.recognised_value, 2)
    rate = flt(frappe.db.get_value("VAT Rate", agreement.vat_rate, "rate")) if agreement.vat_rate else 0
    return {
        "operation_kind": agreement.lease_kind,
        "amount": flt(agreement.recognised_value, 2),
        "vat_amount": round(flt(base * rate / 100), 2),
    }


def fill_from_lease(doc):
    for field, value in lease_values(_get(doc, "lease")).items():
        _set(doc, field, value)


@on_create(DOCTYPE)
def on_create_receipt(doc):
    _set(doc, "posting_date", frappe.utils.today())
    if not _get(doc, "organization"):
        _set(doc, "organization", _user_organization())
    if not _get(doc, "lease"):
        fill_from_lease(doc)
    _set(doc, "comment", None)


@on_copy(DOCTYPE)
def on_copy_receipt(doc, source):
    """New number and the current date; the lease is kept from the original."""
    _set(doc, "posting_date", frappe.utils.today())


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """A lease of another organization is cleared."""
    lease = _get(doc, "lease")
    if lease and frappe.db.get_value("Lease Agreement", lease, "organization") != _get(doc, "organization"):
        _set(doc, "lease", None)
        fill_from_lease(doc)


@on_change(DOCTYPE, "lease")
def on_change_lease(doc, row=None):
    fill_from_lease(doc)


@choice(DOCTYPE, "lease", message="Договір «{значення}» не підходить: потрібен договір організації документа без позначки на видалення")
def choose_lease(doc, row=None):
    filters = {"deletion_mark": 0}
    organization = _get(doc, "organization")
    if organization:
        filters["organization"] = organization
    return filters
