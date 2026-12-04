# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Leased Asset Return: reactions and choices of the header (MAI-025).

Source of truth: docs/майно/повернення-з-оренди.md (section «Поведінка полів › Шапка»).
"""

import frappe

from beeone_app.assets import lease_state
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Leased Asset Return"


def _get(doc, field, default=None):
    value = doc.get(field, default) if hasattr(doc, "get") else getattr(doc, field, default)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def fill_amount(doc):
    """`amount` is the value of the open receipt of the lease (not edited by hand)."""
    lease = _get(doc, "lease")
    receipt = lease_state.open_receipt(lease, exclude=_get(doc, "name")) if lease else None
    _set(doc, "amount", receipt.amount if receipt else 0)


@on_create(DOCTYPE)
def on_create_return(doc):
    _set(doc, "lease", None)
    _set(doc, "amount", 0)
    _set(doc, "comment", None)


@on_copy(DOCTYPE)
def on_copy_return(doc, source):
    fill_amount(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """A lease of another organization is cleared."""
    lease = _get(doc, "lease")
    if lease and frappe.db.get_value("Lease Agreement", lease, "organization") != _get(doc, "organization"):
        _set(doc, "lease", None)
        _set(doc, "amount", 0)


@on_change(DOCTYPE, "lease")
def on_change_lease(doc, row=None):
    fill_amount(doc)


@choice(DOCTYPE, "lease", message="Договір «{значення}» не підходить: потрібна операційна оренда з відкритим отриманням")
def choose_lease(doc, row=None):
    names = lease_state.leases_with_open_receipt(_get(doc, "organization"))
    return {"lease_kind": lease_state.OPERATING, "name": ["in", names or [""]]}
