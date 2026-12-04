# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe
from frappe import _
from frappe.model.document import Document

TOTALS = "Management Totals"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}


def has_permission(doc, ptype=None, user=None, **kwargs):
    if ptype in WRITE_RIGHTS:
        return False
    from frappe.beeone.registers.rights import has_row_access

    return has_row_access(doc, user, TOTALS)


def permission_query_conditions(user=None):
    from frappe.beeone.registers.rights import query_conditions

    return query_conditions(TOTALS, user)


class ManagementTotals(Document):
    """Monthly totals of Management Entry. Written only by the platform (frappe.beeone.accounting_totals)."""
