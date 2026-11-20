# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-243: behaviour of the «Account» parameter of the report «Journal Order» (docs/бухоблік/звіт-журнал-ордер.md)."""

import json

import frappe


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


@frappe.whitelist()
def account_changed(filters, account=None):
    """A changed account keeps only the subconto filters of its kinds; «By subconto» needs a subconto."""
    filters = frappe._dict(frappe.parse_json(filters) if isinstance(filters, str) else (filters or {}))
    account = account or filters.get("account")
    kinds = _account_kinds(account)
    rows = filters.get("subconto_filters") or []
    if isinstance(rows, str):
        rows = json.loads(rows) if rows.strip() else []
    rows = [row for row in rows if (row.get("kind") if hasattr(row, "get") else None) in kinds]
    return {
        "subconto_filters": rows,
        "by_subconto": int(filters.get("by_subconto") or 0) if kinds else 0,
        "kinds": kinds,
    }
