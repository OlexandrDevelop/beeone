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


@frappe.whitelist()
def my_defaults():
    """The command «Мої налаштування» (KOM-164): opens the record of the current user, creating it on the first call."""
    from hivefirm.company.user_defaults import ensure_user_default

    user = frappe.session.user
    if user in ("Administrator", "Guest"):
        frappe.throw(frappe._("Settings are kept for named users only"), frappe.ValidationError)
    name = ensure_user_default(user)
    return frappe.get_doc("User Default", name).as_dict()
