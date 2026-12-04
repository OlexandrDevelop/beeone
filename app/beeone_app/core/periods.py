# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Closed-period query for the forms (a date field is read-only when the period of the document is closed)."""

import frappe


@frappe.whitelist()
def is_closed(date=None, organization=None) -> bool:
    """True when the date falls into a period closed for the current user (platform period lock rules)."""
    if not date:
        return False
    from beeone_app.company.policy import lock_date

    return bool(lock_date(organization, date))
