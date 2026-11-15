# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Ledger Policy queries, slice_last helper and cache."""

import datetime
from typing import Any
import frappe
from frappe.beeone.registers import slice_last
from frappe.utils import getdate

from hivefirm.ledger.doctype.ledger_policy.ledger_policy import ensure_register


def policy_on(organization: str, date: str | datetime.date | None = None) -> dict[str, Any] | None:
    """Return latest Ledger Policy record on or before given date for an organization."""
    if not organization:
        return None

    if date is None:
        date = frappe.utils.today()

    date_str = str(getdate(date))

    # Transaction cache on frappe.local
    if not hasattr(frappe.local, "ledger_policy_cache"):
        frappe.local.ledger_policy_cache = {}

    user = getattr(frappe.session, "user", "Administrator")
    cache_key = (user, organization, date_str)
    if cache_key in frappe.local.ledger_policy_cache:
        return frappe.local.ledger_policy_cache[cache_key]

    ensure_register()

    try:
        if hasattr(frappe, "has_permission") and not frappe.has_permission("Ledger Policy", "read"):
            frappe.local.ledger_policy_cache[cache_key] = None
            return None

        if user != "Administrator" and hasattr(frappe, "permissions"):
            from frappe.beeone.registers import rights
            allowed = rights.allowed_values("Ledger Policy", user)
            org_allowed = allowed.get("organization")
            if org_allowed is not None and organization not in org_allowed:
                frappe.local.ledger_policy_cache[cache_key] = None
                return None

        rows = slice_last("Ledger Policy", at=date_str, filters={"organization": organization})
        res = rows[0] if rows else None
    except (frappe.PermissionError, Exception):
        res = None

    frappe.local.ledger_policy_cache[cache_key] = res
    return res


def ledger_enabled_on(organization: str, date: str | datetime.date | None = None) -> bool:
    """Return True if organization has ledger_enabled=1 on given date, else False."""
    policy = policy_on(organization, date)
    if not policy:
        return False
    val = policy.get("ledger_enabled") if isinstance(policy, dict) else getattr(policy, "ledger_enabled", False)
    return bool(val)


def organizations_with_ledger(date: str | datetime.date | None = None) -> list[str]:
    """Return list of organization names with ledger_enabled=1 on given date."""
    if date is None:
        date = frappe.utils.today()
    date_str = str(getdate(date))

    ensure_register()

    try:
        slices = slice_last("Ledger Policy", at=date_str)
    except frappe.PermissionError:
        return []

    return [
        row["organization"]
        for row in slices
        if row.get("ledger_enabled") and row.get("organization")
    ]
