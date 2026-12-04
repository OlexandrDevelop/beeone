# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-236: behaviour of the «Account» parameter of the report «Ledger Account Analysis» (docs/бухоблік/звіт-аналіз-рахунку.md)."""

import json

import frappe

from beeone_app.ledger.report.ledger_account_analysis.ledger_account_analysis import check_access


def _get(obj, key, default=None):
    return obj.get(key, default) if hasattr(obj, "get") else getattr(obj, key, default)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _filter_rows(filters):
    rows = _get(filters, "subconto_filters") or []
    if isinstance(rows, str):
        rows = json.loads(rows) if rows.strip() else []
    if isinstance(rows, dict):
        rows = [{"kind": kind, "value": value} for kind, value in rows.items()]
    return list(rows)


def _account_kinds(account):
    """Subconto kinds of the account (and of its subaccounts when it is a group)."""
    if not account:
        return []
    names = [account]
    level = [account]
    while level:
        level = frappe.get_all("Ledger Account", filters={"parent_account": ["in", level]}, pluck="name")
        names.extend(name for name in level if name not in names)
    return frappe.get_all(
        "Ledger Account Subconto",
        filters={"parent": ["in", names], "parenttype": "Ledger Account"},
        pluck="subconto_kind",
    )


def on_account_change(filters, account=None):
    """Drop the subconto filters the new account has no kind for; drop the currency of a non-currency account."""
    account = account or _get(filters, "account")
    values = (
        frappe.db.get_value("Ledger Account", account, ["is_group", "currency_accounting"], as_dict=True)
        if account
        else None
    )
    kinds = set(_account_kinds(account))
    _set(
        filters,
        "subconto_filters",
        [row for row in _filter_rows(filters) if (_get(row, "kind") or _get(row, "subconto_kind")) in kinds],
    )
    keeps_currency = bool(values and int(values.currency_accounting or 0))
    if values and int(values.is_group or 0) and not keeps_currency:
        from beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance import _keeps

        keeps_currency = bool(_keeps(account, "currency_accounting"))
    if not keeps_currency:
        _set(filters, "currency", None)
    return filters


@frappe.whitelist()
def account_changed(filters, account=None):
    """Server side of the client's «Account» change: the adjusted filter values."""
    check_access()
    filters = frappe._dict(frappe.parse_json(filters) if isinstance(filters, str) else (filters or {}))
    on_account_change(filters, account)
    return {key: filters.get(key) for key in ("subconto_filters", "currency")}
