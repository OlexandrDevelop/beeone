# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Regulated Report: base document of the tax reporting subsystem (ZVT-009).

Single source of truth: docs/звітність/регламентований-звіт.md. This module holds the structure, numbering and
row-level security by organization; the movements of «Розрахунки з бюджетом» are in
tax_reporting/budget_settlement_movements.py (T-2263); filling, checks and state transitions belong to later tasks.
"""

import frappe
from frappe import _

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

    def make_movements(self):
        from hivefirm.tax_reporting.budget_settlement_movements import BUDGET_SETTLEMENT, report_rows

        return {BUDGET_SETTLEMENT: report_rows(self)}

    def _check_before_unpost(self):
        super()._check_before_unpost()
        from hivefirm.tax_reporting.budget_settlement_movements import SUBMITTED_STATUSES

        if self.get("status") in SUBMITTED_STATUSES:
            frappe.throw(_("Звіт подано: створіть уточнюючий"))
