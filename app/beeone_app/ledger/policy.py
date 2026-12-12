# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Ledger Policy queries, slice_last helper and cache."""

import datetime
from typing import Any
import frappe
from frappe.beeone.registers import slice_last
from frappe.utils import getdate

from beeone_app.ledger.doctype.ledger_policy.ledger_policy import ensure_register

POLICY_FIELDS = ("ledger_enabled", "statement_form", "result_closing_period", "comment")


def policy_on(organization: str, date: str | datetime.date | None = None) -> dict[str, Any] | None:
    """Return latest Ledger Policy record on or before given date for an organization."""
    if not organization:
        return None

    if date is None:
        date = frappe.utils.today()

    date_str = str(getdate(date))

    # Transaction cache on frappe.local; the policy is a fact about the organization, the same for every user
    if not hasattr(frappe.local, "ledger_policy_cache"):
        frappe.local.ledger_policy_cache = {}

    cache_key = (organization, date_str)
    if cache_key in frappe.local.ledger_policy_cache:
        return frappe.local.ledger_policy_cache[cache_key]

    ensure_register()

    # a system read: server checks (posting, closing, reports) must not depend on the user's right to read
    # the register; a place that shows the policy to the user checks policy_visible itself
    from frappe.beeone import db

    rows = db.select_last(
        "Ledger Policy",
        ["organization"],
        ["organization", "period", *POLICY_FIELDS],
        "period",
        getdate(date_str),
        filters={"organization": organization},
    )
    res = rows[0] if rows else None

    frappe.local.ledger_policy_cache[cache_key] = res
    return res


def policy_visible(organization: str, user: str | None = None) -> bool:
    """True when the user may read the Ledger Policy of the organization (read right and the organization's rights)."""
    user = user or frappe.session.user
    if not frappe.has_permission("Ledger Policy", "read", user=user):
        return False
    if user == "Administrator":
        return True
    from frappe.beeone.registers import rights

    org_allowed = rights.allowed_values("Ledger Policy", user).get("organization")
    return org_allowed is None or organization in org_allowed


def ledger_enabled_on(organization: str, date: str | datetime.date | None = None) -> bool:
    """Return True if organization has ledger_enabled=1 on given date, else False."""
    policy = policy_on(organization, date)
    if not policy:
        return False
    val = policy.get("ledger_enabled") if isinstance(policy, dict) else getattr(policy, "ledger_enabled", False)
    return bool(val)


# the documents of the opening balances stand at the end of the day before the start of the ledger (T-2845)
OPENING_DOCTYPES = ("Opening Balance Entry",)


def ledger_check_date(doc, date: str | datetime.date | None = None):
    """The date the policy is checked on for the document: an opening balance document (the end of the day before the
    start of the ledger) is checked on the next day, every other document on its own date."""
    if doc.doctype in OPENING_DOCTYPES and date:
        return getdate(date) + datetime.timedelta(days=1)
    return date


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
