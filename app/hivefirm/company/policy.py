# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Accounting Policy: system fill of the first record of an organization (KOM-130)."""

import frappe
from frappe.utils import getdate, nowdate


RESOURCES = (
    "tax_system",
    "single_tax_rate",
    "vat_payer",
    "cost_method",
    "cash_basis_income_expense",
    "vat_return_periodicity",
    "ssc_self_payer",
    "ssc_base_kind",
    "create_bad_debt_reserve",
)


def initial_values(organization):
    """The KOM-130 initial resource values of the first record of an organization."""
    sole_proprietor = (
        bool(organization)
        and frappe.db.get_value("Organization", organization, "legal_entity_kind") == "individual_entrepreneur"
    )
    return {
        "tax_system": "general",
        "vat_payer": 0,
        "cost_method": "average_month",
        "cash_basis_income_expense": 0,
        "ssc_self_payer": 1 if sole_proprietor else 0,
        "ssc_base_kind": "minimum" if sole_proprietor else "",
        "create_bad_debt_reserve": 0,
    }


def last_values(organization, on=None):
    """Resource values of the latest record of the organization on the date (slice last); None if it has none."""
    if not organization:
        return None
    rows = frappe.get_all(
        "Accounting Policy",
        filters={"organization": organization, "valid_from": ["<=", getdate(on or nowdate())]},
        fields=list(RESOURCES),
        order_by="valid_from desc",
        limit=1,
    )
    return rows[0] if rows else None


def values_for_new_record(organization, on=None):
    """Resources for a new record: copy of the last record of the organization, else the initial values."""
    values = last_values(organization, on)
    return dict(values) if values else initial_values(organization)


def ensure_first_policy(organization):
    """Create the first Accounting Policy record of the organization if it has none; return its name or None.

    Runs as the system (no role check). Idempotent.
    """
    if frappe.db.exists("Accounting Policy", {"organization": organization}):
        return None

    policy = frappe.get_doc(
        {
            "doctype": "Accounting Policy",
            "organization": organization,
            "valid_from": getdate(nowdate()).replace(day=1),
            **initial_values(organization),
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
