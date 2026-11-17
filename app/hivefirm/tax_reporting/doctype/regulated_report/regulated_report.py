# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Regulated Report: base document of the tax reporting subsystem (ZVT-009).

Single source of truth: docs/звітність/регламентований-звіт.md. This module holds the structure, numbering and
row-level security by organization; filling, checks, movements and state transitions belong to later tasks.
"""

import frappe

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "РЗ"
ADMIN_ROLE = "Адміністратор"


def _allowed_organizations(user) -> list[str] | None:
    """Organizations the user is limited to by User Permission; None when there is no limit."""
    if user == "Administrator":
        return None
    roles = frappe.get_roles(user)
    if "System Manager" in roles or ADMIN_ROLE in roles:
        return None
    allowed = frappe.get_all(
        "User Permission", filters={"user": user, "allow": "Organization"}, pluck="for_value", ignore_permissions=True
    )
    return allowed or None


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    allowed = _allowed_organizations(user)
    if allowed is None:
        return True
    return (doc.get("organization") or None) in allowed


def permission_query_conditions(user=None, **kwargs):
    user = user or frappe.session.user
    allowed = _allowed_organizations(user)
    if allowed is None:
        return ""
    return "`tabRegulated Report`.`organization` in ({})".format(", ".join(frappe.db.escape(o) for o in allowed))


class RegulatedReport(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)
