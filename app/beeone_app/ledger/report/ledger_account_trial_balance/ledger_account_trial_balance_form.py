# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BUH-143: behaviour of the «Account» parameter of the report «Ledger Account Trial Balance» (docs/бухоблік/звіт-осв-по-рахунку.md)."""

import json

import frappe

from beeone_app.core.choice import choice
from beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance import (
    LEVEL_CURRENCY,
    LEVEL_SUBACCOUNTS,
)

REPORT = "Ledger Account Trial Balance"


def _get(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) or hasattr(obj, "get") else getattr(obj, key, default)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _filter_rows(filters):
    rows = _get(filters, "subconto_filters") or []
    if isinstance(rows, str):
        rows = json.loads(rows) if rows.strip() else []
    return list(rows)


def _account_kinds(account):
    """Subconto kinds of the account in their order."""
    if not account:
        return []
    return frappe.get_all(
        "Ledger Account Subconto",
        filters={"parent": account, "parenttype": "Ledger Account"},
        pluck="subconto_kind",
        order_by="idx asc",
    )


def on_account_change(filters, account=None):
    """Rebuild grouping, subconto filters, quantity and currency for the newly chosen account."""
    account = account or _get(filters, "account")
    values = (
        frappe.db.get_value("Ledger Account", account, ["is_group", "quantity_accounting", "currency_accounting"], as_dict=True)
        if account
        else None
    )
    kinds = _account_kinds(account)
    levels = ([LEVEL_SUBACCOUNTS] if values and int(values.is_group or 0) else []) + kinds
    _set(filters, "levels", levels)
    _set(filters, "subconto_filters", [row for row in _filter_rows(filters) if _get(row, "kind") in kinds])
    _set(filters, "with_quantity", 1 if values and int(values.quantity_accounting or 0) else 0)
    if not (values and int(values.currency_accounting or 0)):
        _set(filters, "currency", None)
    if not (_get(filters, "with_quantity") or _get(filters, "currency")):
        _set(filters, "with_amount", 1)  # the amount is the only indicator the account has
    return filters


@frappe.whitelist()
def account_changed(filters, account=None):
    """Server side of the client's «Account» change: returns the adjusted filter values."""
    filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
    filters = frappe._dict(filters)
    on_account_change(filters, account)
    return {key: filters.get(key) for key in ("levels", "subconto_filters", "with_quantity", "currency", "with_amount")}


def level_choices(account):
    """Levels available for the account: its subconto kinds, «Субрахунки», «Валюта»."""
    return [LEVEL_SUBACCOUNTS, *_account_kinds(account), LEVEL_CURRENCY]


@frappe.whitelist()
def get_level_choices(account=None, txt=""):
    """The levels by their names: «Номенклатура», «Склади», «Партії», not the codes of the subconto kinds."""
    out = []
    for name in level_choices(account):
        label = frappe.db.get_value("Subconto Kind", name, "kind_name") or name
        if (txt or "").lower() in f"{name} {label}".lower():
            out.append({"value": name, "label": label, "description": ""})
    return out


@choice(REPORT, "levels", message="Рівень «{значення}» недоступний для вибраного рахунку")
def levels_choice(doc, row=None):
    """Condition for the grouping levels: only the chosen account's subconto kinds, «Субрахунки» and «Валюта»."""
    return {"name": ["in", level_choices(_get(doc, "account"))]}
