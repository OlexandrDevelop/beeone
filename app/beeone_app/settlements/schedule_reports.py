# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Shared parts of the reports of the payment schedules and the credit lines (T-2779): the filters, the access."""

import frappe
from frappe import _
from frappe.utils import getdate

DIRECTIONS = {"Customers": "receipt", "Suppliers": "payment"}
DIRECTION_LABELS = {"receipt": "Customers", "payment": "Suppliers"}


def prepare(filters) -> frappe._dict:
    filters = frappe._dict(filters or {})
    filters.as_of_date = getdate(filters.get("as_of_date") or frappe.utils.today())
    if filters.get("payments_from") and filters.get("payments_to") and getdate(filters.payments_from) > getdate(filters.payments_to):
        frappe.throw(_("Початок періоду пізніше кінця"))
    return filters


def allowed_organizations(filters):
    """The organization of the filter; else the organizations of the user's restrictions (None — all)."""
    if filters.get("organization"):
        return [filters.organization]
    if frappe.session.user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(frappe.session.user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


def state_filters(filters) -> dict:
    """The filters of `schedule_state.stages` from the report filters."""
    result = {field: filters.get(field) for field in ("counterparty", "contract", "currency") if filters.get(field)}
    direction = DIRECTIONS.get(filters.get("direction") or "All")
    if direction:
        result["direction"] = direction
    organizations = allowed_organizations(filters)
    if organizations is not None:
        result["organizations"] = organizations
    return result


def direction_label(direction) -> str:
    return _(DIRECTION_LABELS.get(direction) or "")
