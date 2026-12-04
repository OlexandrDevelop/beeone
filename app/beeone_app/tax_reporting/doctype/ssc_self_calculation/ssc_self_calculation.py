# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""SSC Self Calculation: quarterly ESV of a sole proprietor for oneself (ZVT-016).

Single source of truth: docs/звітність/есв-фоп-за-себе.md. This module holds the structure, numbering and
row-level security by organization and the Budget Settlement movements (tax_reporting/budget_settlement_movements.py,
T-2263); filling and checks belong to later tasks.
"""

import frappe

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ЄС"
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
    return "`tabSSC Self Calculation`.`organization` in ({})".format(", ".join(frappe.db.escape(o) for o in allowed))


class SSCSelfCalculation(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def make_movements(self):
        from beeone_app.tax_reporting.budget_settlement_movements import BUDGET_SETTLEMENT, ssc_rows

        return {BUDGET_SETTLEMENT: ssc_rows(self)}
