# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Filter behaviour of the Cash Balance Report form (GRO-310, FND-004, FND-005).

Source of truth: docs/гроші/звіт-грошові-кошти.md, "Параметри і відбори" (Поведінка параметрів).
The filters are a pseudo-document `Cash Balance Report`: organization, cash_kind, cash_account,
currency, period_from, period_to. The calculation is GRO-311.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change

DOCTYPE = "Cash Balance Report"
KIND_DOCTYPES = {"cash": "Cash Box", "bank": "Bank Account"}
DOCTYPE_KINDS = {value: key for key, value in KIND_DOCTYPES.items()}

MESSAGE_FOREIGN_ACCOUNT = "Каса/рахунок не належить вибраній організації"
MESSAGE_KIND_MISMATCH = "Каса/рахунок не відповідає типу грошових коштів"


def _get(doc, key, default=None):
    value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        setattr(doc, key, value)


def _account_ref(doc):
    """(kind, name) of the selected cash box / bank account, kind resolved from the record itself."""
    name = _get(doc, "cash_account")
    if not name:
        return None, None
    kind = _get(doc, "cash_kind")
    if kind in KIND_DOCTYPES and frappe.db.exists(KIND_DOCTYPES[kind], name):
        return kind, name
    for other, doctype in KIND_DOCTYPES.items():
        if frappe.db.exists(doctype, name):
            return other, name
    return None, name


def _account_organization(kind, name):
    if kind == "cash":
        return frappe.db.get_value("Cash Box", name, "organization")
    row = frappe.db.get_value("Bank Account", name, ["owner_type", "owner"], as_dict=True)
    if row and row.owner_type == "organization":
        return row.owner
    return None


def _accounts(kind, organization=None):
    """Names of the not-deleted cash boxes / bank accounts of the kind, of the organization when given."""
    if kind == "cash":
        filters = {"deletion_mark": 0}
        if organization:
            filters["organization"] = organization
        return frappe.get_all("Cash Box", filters=filters, pluck="name")
    filters = {"deletion_mark": 0}
    if organization:
        filters.update({"owner_type": "organization", "owner": organization})
    return frappe.get_all("Bank Account", filters=filters, pluck="name")


def _matching_accounts(doc):
    kind = _get(doc, "cash_kind")
    organization = _get(doc, "organization")
    kinds = [kind] if kind in KIND_DOCTYPES else list(KIND_DOCTYPES)
    names = []
    for item in kinds:
        names.extend(_accounts(item, organization))
    return names


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """Clears the cash box / bank account that does not belong to the new organization."""
    organization = _get(doc, "organization")
    kind, name = _account_ref(doc)
    if not name or not organization:
        return
    if kind is None or _account_organization(kind, name) != organization:
        _set(doc, "cash_account", None)


@on_change(DOCTYPE, "cash_kind")
def on_change_cash_kind(doc, row=None):
    """Narrows cash_account to the kind: a selected record of another kind is cleared."""
    kind = _get(doc, "cash_kind")
    name = _get(doc, "cash_account")
    if not kind or not name:
        return
    if not frappe.db.exists(KIND_DOCTYPES.get(kind, ""), name):
        _set(doc, "cash_account", None)


@on_change(DOCTYPE, "cash_account")
def on_change_cash_account(doc, row=None):
    """Sets an empty cash_kind from the selected record; the currency is not changed."""
    if _get(doc, "cash_kind") or not _get(doc, "cash_account"):
        return
    kind, name = _account_ref(doc)
    if kind and name:
        _set(doc, "cash_kind", kind)


@on_change(DOCTYPE, "period_from")
def on_change_period_from(doc, row=None):
    """Changing the period does not touch the other parameters."""


@on_change(DOCTYPE, "period_to")
def on_change_period_to(doc, row=None):
    """Changing the period does not touch the other parameters."""


@choice(DOCTYPE, "cash_account", message="Каса/рахунок не належить вибраній організації або типу")
def choice_cash_account(doc, row=None):
    """Cash boxes / bank accounts of the chosen organization (all available when empty) and kind, not marked for deletion."""
    return {"name": ["in", _matching_accounts(doc) or [""]]}


@choice(DOCTYPE, "currency", message="Валюта не використовується в касах/рахунках")
def choice_currency(doc, row=None):
    """Currencies that the cash boxes / bank accounts of the chosen organization and kind have."""
    currencies = set()
    kind = _get(doc, "cash_kind")
    organization = _get(doc, "organization")
    for item in [kind] if kind in KIND_DOCTYPES else list(KIND_DOCTYPES):
        names = _accounts(item, organization)
        if names:
            currencies.update(
                frappe.get_all(KIND_DOCTYPES[item], filters={"name": ["in", names]}, pluck="currency")
            )
    currencies.discard(None)
    return {"name": ["in", sorted(currencies) or [""]]}


@choice(DOCTYPE, "organization", message="Організація недоступна")
def choice_organization(doc, row=None):
    """Organizations available to the user (row level security applies to the Link search itself)."""
    return {}


def validate_account(filters):
    """Server check of cash_account against organization and cash_kind (call from execute)."""
    name = _get(filters, "cash_account")
    if not name:
        return filters
    kind, name = _account_ref(filters)
    if kind is None:
        frappe.throw(MESSAGE_KIND_MISMATCH)
    organization = _get(filters, "organization")
    if organization and _account_organization(kind, name) != organization:
        frappe.throw(MESSAGE_FOREIGN_ACCOUNT)
    selected = _get(filters, "cash_kind")
    if selected and selected != kind:
        frappe.throw(MESSAGE_KIND_MISMATCH)
    return filters
