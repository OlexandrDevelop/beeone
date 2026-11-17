# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Management Entry: postings of the management ledger (FIN-013). Written only by the RecordSet of a registrar."""

import frappe
from frappe import _
from frappe.model.document import Document

REGISTER = "Management Entry"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Nobody changes the register by hand; rows are limited by the allowed organizations."""
    if ptype in WRITE_RIGHTS:
        return False
    from frappe.beeone.registers.rights import has_row_access

    return has_row_access(doc, user, REGISTER)


def permission_query_conditions(user=None):
    from frappe.beeone.registers.rights import query_conditions

    return query_conditions(REGISTER, user)


class ManagementEntry(Document):
    def before_insert(self):
        # the register is written by posting (record sets), which does not go through the document insert
        frappe.throw(_("Управлінський регістр змінюють лише документи проведення"), frappe.PermissionError)
