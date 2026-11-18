# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Accounting Policy: system fill of the first record of an organization (KOM-130)."""

import frappe
from frappe.utils import getdate, nowdate


def ensure_first_policy(organization):
    """Create the first Accounting Policy record of the organization if it has none; return its name or None.

    Runs as the system (no role check). Idempotent.
    """
    if frappe.db.exists("Accounting Policy", {"organization": organization}):
        return None

    sole_proprietor = frappe.db.get_value("Organization", organization, "legal_entity_kind") == "individual_entrepreneur"
    policy = frappe.get_doc(
        {
            "doctype": "Accounting Policy",
            "organization": organization,
            "valid_from": getdate(nowdate()).replace(day=1),
            "tax_system": "general",
            "vat_payer": 0,
            "cost_method": "average_month",
            "cash_basis_income_expense": 0,
            "ssc_self_payer": 1 if sole_proprietor else 0,
            "ssc_base_kind": "minimum" if sole_proprietor else "",
            "create_bad_debt_reserve": 0,
        }
    )
    policy.insert(ignore_permissions=True)
    return policy.name


def fill_missing_policies():
    """Give every organization without any Accounting Policy its first record (after_migrate)."""
    if not frappe.db.table_exists("Accounting Policy") or not frappe.db.table_exists("Organization"):
        return
    for organization in frappe.get_all("Organization", pluck="name"):
        ensure_first_policy(organization)
