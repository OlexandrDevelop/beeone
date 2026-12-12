# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-024: Ledger Account «Код» / «Батьківський рахунок» behaviour (docs/бухоблік/план-рахунків.md)."""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Ledger Account"
INHERITED_FLAGS = ("account_kind", "off_balance", "quantity_accounting", "currency_accounting")


def _get(doc, key, default=None):
    return doc.get(key, default) if isinstance(doc, dict) or hasattr(doc, "get") else getattr(doc, key, default)


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        setattr(doc, key, value)


def _subconto_rows(doc):
    return list(_get(doc, "subconto") or [])


def _set_subconto(doc, rows):
    if isinstance(doc, dict):
        doc["subconto"] = rows
    else:
        doc.set("subconto", rows)


@frappe.whitelist()
def new_subaccount_defaults(parent):
    """Values for a new account opened by the «Створити субрахунок» command on `parent`."""
    return {"code": parent, "parent_account": parent}


@on_create(DOCTYPE)
def fill_new_account(doc):
    _set(doc, "code", None)
    _set(doc, "account_kind", "active_passive")
    _set(doc, "is_predefined", 0)
    context = doc.flags.get("create_context") if getattr(doc, "flags", None) else None
    context = context or {}
    parent = context.get("parent")
    if parent and frappe.db.exists(DOCTYPE, parent):
        for key, value in new_subaccount_defaults(parent).items():
            _set(doc, key, value)
        return
    group = context.get("group")
    if group and frappe.db.exists(DOCTYPE, group):
        _set(doc, "parent_account", group)


@on_copy(DOCTYPE)
def clear_copied_code(doc, source):
    _set(doc, "code", None)
    _set(doc, "is_predefined", 0)
    _set_subconto(
        doc,
        [
            {"subconto_kind": r.subconto_kind, "turnover_only": r.turnover_only, "is_required": r.is_required}
            for r in getattr(source, "subconto", None) or []
        ],
    )


@on_change(DOCTYPE, "subconto.subconto_kind")
def reset_turnover_only(doc, row=None):
    if row is not None:
        _set(row, "turnover_only", 0)


@choice(DOCTYPE, "subconto.subconto_kind")
def subconto_kind_choice(doc, row=None):
    own = _get(row, "name") if row is not None else None
    used = [
        _get(r, "subconto_kind")
        for r in _subconto_rows(doc)
        if _get(r, "subconto_kind") and (own is None or _get(r, "name") != own)
    ]
    return {"name": ["not in", used]} if used else {}


@on_change(DOCTYPE, "code")
def suggest_parent(doc, row=None):
    code = _get(doc, "code")
    if _get(doc, "parent_account") or not code:
        return
    codes = frappe.get_all(DOCTYPE, pluck="name")
    prefixes = [c for c in codes if c != code and code.startswith(c)]
    if prefixes:
        _set(doc, "parent_account", max(prefixes, key=len))


@on_change(DOCTYPE, "parent_account")
def inherit_from_parent(doc, row=None):
    parent = _get(doc, "parent_account")
    if not parent:
        return
    if _subconto_rows(doc):
        confirm(f"Заповнити ознаки і субконто з рахунку {parent}?", key=f"inherit:{parent}")
    source = frappe.get_doc(DOCTYPE, parent)
    for flag in INHERITED_FLAGS:
        _set(doc, flag, source.get(flag))
    _set_subconto(
        doc,
        [{"subconto_kind": r.subconto_kind, "turnover_only": r.turnover_only, "is_required": r.is_required} for r in source.subconto],
    )


def _descendants(name):
    found, queue = set(), [name]
    while queue:
        children = frappe.get_all(DOCTYPE, filters={"parent_account": ["in", queue]}, pluck="name")
        queue = [c for c in children if c not in found and c != name]
        found.update(queue)
    return found


@choice(DOCTYPE, "parent_account")
def parent_account_choice(doc, row=None):
    own = _get(doc, "name") or _get(doc, "code")
    excluded = {own} | _descendants(own) if own else set()
    filters = {"off_balance": 1 if _get(doc, "off_balance") else 0}
    if excluded:
        filters["name"] = ["not in", sorted(excluded)]
    return filters
