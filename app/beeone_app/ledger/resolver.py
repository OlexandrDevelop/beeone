# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Account lookup A2 of «Рахунки обліку»: key chain, parent objects, currency account (BUH-046)."""

from collections import namedtuple

import frappe

from beeone_app.ledger.data.default_accounts import default_account, default_element

AccountResult = namedtuple("AccountResult", ["account", "expense_element"])

CURRENCY_PAIRS = {"361": "362", "631": "632"}
MAX_DEPTH = 50


def clear_account_cache(doc=None, method=None):
    """Drop the per-document cache; hook for the end of on_submit / on_cancel."""
    frappe.local.account_cache = {}


def _object_chain(obj, purpose):
    """Return [(object_type, name)] for the object and its parents, nearest first."""
    if not obj:
        return []
    if purpose in ("settlements", "advances"):
        chain = [("Counterparty Contract", obj)]
        counterparty = frappe.db.get_value("Counterparty Contract", obj, "counterparty")
        if counterparty:
            chain.append(("Counterparty", counterparty))
        return chain
    if purpose == "income_expense":
        chain, seen, name = [], set(), obj
        while name and name not in seen and len(seen) < MAX_DEPTH:
            seen.add(name)
            chain.append(("Income Expense Item", name))
            name = frappe.db.get_value("Income Expense Item", name, "parent_item")
        return chain
    # items: the item, its category, then item groups upwards
    chain = [("Item", obj)]
    values = frappe.db.get_value("Item", obj, ["category", "parent_item"], as_dict=True) or {}
    if values.get("category"):
        chain.append(("Item Category", values.category))
    seen, name = {obj}, values.get("parent_item")
    while name and name not in seen and len(seen) < MAX_DEPTH:
        seen.add(name)
        chain.append(("Item", name))
        name = frappe.db.get_value("Item", name, "parent_item")
    return chain


def _find(purpose, organization, object_type, obj, warehouse):
    filters = {
        "account_purpose": purpose,
        "organization": organization or ["is", "not set"],
        "object_type": object_type or ["is", "not set"],
        "object": obj or ["is", "not set"],
        "warehouse": warehouse or ["is", "not set"],
    }
    return frappe.db.get_value(
        "Ledger Account Mapping",
        filters,
        ["account", "currency_account", "expense_element"],
        as_dict=True,
        order_by="creation desc",
    )


def _lookup(purpose, organization, obj, warehouse):
    for object_type, name in _object_chain(obj, purpose):
        for org, wh in ((organization, warehouse), (organization, None), (None, warehouse), (None, None)):
            row = _find(purpose, org, object_type, name, wh)
            if row:
                return row
    for org, wh in ((organization, warehouse), (organization, None), (None, None)):
        row = _find(purpose, org, None, None, wh)
        if row:
            return row
    return None


def account_for(purpose, organization, obj=None, warehouse=None, *, contract=None, currency=False, sign=None):
    """Return AccountResult(account, expense_element) for the purpose, organization, object and warehouse."""
    cache = getattr(frappe.local, "account_cache", None)
    if cache is None:
        cache = frappe.local.account_cache = {}
    key = (purpose, organization, obj, warehouse, contract, bool(currency), sign)
    if key in cache:
        return cache[key]

    # the contract of settlements is the lookup object
    lookup_obj = contract if purpose in ("settlements", "advances") and contract else obj
    row = _lookup(purpose, organization, lookup_obj, warehouse)
    if row:
        account = row.account
        if currency:
            account = row.currency_account or CURRENCY_PAIRS.get(account, account)
        result = AccountResult(account, row.expense_element or "other")
    else:
        result = AccountResult(
            default_account(purpose, item=obj, warehouse=warehouse, contract=lookup_obj, currency=currency, sign=sign),
            default_element(purpose, obj),
        )
    cache[key] = result
    return result
