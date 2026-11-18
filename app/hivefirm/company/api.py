# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Whitelisted company API (KOM-155)."""

import frappe
from hivefirm.company.responsible import get_responsible


@frappe.whitelist()
def responsible_on_date(organization, kind, on_date):
    """The responsible person of the organization on the date; needs read rights."""
    frappe.has_permission("Responsible Person", "read", throw=True)
    frappe.has_permission("Organization", "read", doc=organization, throw=True)
    return get_responsible(organization, kind, on_date)
