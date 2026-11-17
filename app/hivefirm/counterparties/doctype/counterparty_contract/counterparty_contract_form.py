# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header behavior of the Counterparty Contract: counterparty, organization, kind (KNT-017, FND-004, FND-005).

Source of truth: docs/контрагенти/договори-контрагентів.md, "Поведінка полів › Шапка"
(Контрагент, Організація, Вид договору).
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import on_change, on_copy, on_create

DOCTYPE = "Counterparty Contract"
COPIED = ("counterparty", "organization", "contract_kind")
CUSTOMER = "with_customer"
SUPPLIER = "with_supplier"
COMMISSION_AGENT = "with_commission_agent"
CONSIGNOR = "with_consignor"
KINDS = (CUSTOMER, SUPPLIER, COMMISSION_AGENT, CONSIGNOR, "other")


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _context(doc):
    flags = _get(doc, "flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _is_new(doc):
    if hasattr(doc, "is_new"):
        return bool(doc.is_new())
    return not _get(doc, "creation")


def kind_for_counterparty(counterparty):
    """Default kind by the counterparty flags: only supplier -> supplier; otherwise customer."""
    if not counterparty:
        return CUSTOMER
    flags = frappe.db.get_value("Counterparty", counterparty, ["is_customer", "is_supplier"], as_dict=True)
    if flags and flags.is_supplier and not flags.is_customer:
        return SUPPLIER
    return CUSTOMER


def allowed_kinds():
    """Contract kinds that may be chosen; commission kinds depend on the functional options."""
    from hivefirm.company.settings import is_enabled

    kinds = [CUSTOMER, SUPPLIER]
    if is_enabled("use_commission_out"):
        kinds.append(COMMISSION_AGENT)
    if is_enabled("use_commission_in"):
        kinds.append(CONSIGNOR)
    kinds.append("other")
    return kinds


def _default_organization():

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    found = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True)
    return found[0] if len(found) == 1 else None


@on_create(DOCTYPE)
def on_create_contract(doc):
    """Counterparty and kind from the creation context, organization from user settings."""
    context = _context(doc)
    doc.counterparty = context.get("counterparty") or None
    doc.organization = _default_organization()
    kind = context.get("contract_kind")
    doc.contract_kind = kind if kind in KINDS else kind_for_counterparty(doc.counterparty)


@on_copy(DOCTYPE)
def on_copy_contract(doc, source):
    for field in COPIED:
        doc.set(field, _get(source, field))


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    """Before the first save the kind is recomputed by the flags of the new counterparty."""
    if _is_new(doc):
        doc.contract_kind = kind_for_counterparty(_get(doc, "counterparty"))


@choice(DOCTYPE, "counterparty", message="„{значення}“ — група контрагентів, вибрати можна лише елемент")
def choose_counterparty(doc, row=None):
    return {"is_group": 0}


@choice(DOCTYPE, "organization", message="Організація «{значення}» недоступна для вибору")
def choose_organization(doc, row=None):
    # deletion_mark has permlevel 1: exclude by name, as the other forms do
    marked = frappe.get_all("Organization", filters={"deletion_mark": 1}, pluck="name", ignore_permissions=True)
    return {"name": ["not in", marked]} if marked else {}


def read_only_fields(doc):
    """The owner cannot be changed after the first save."""
    return [] if _is_new(doc) else ["counterparty"]


def visible_fields(doc) -> set:
    """The organization is shown only with several organizations in the accounting."""
    from hivefirm.company.settings import is_enabled

    return {"organization"} if is_enabled("use_multiple_organizations") else set()
