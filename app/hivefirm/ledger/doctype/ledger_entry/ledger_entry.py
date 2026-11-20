# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from frappe.model.document import Document

REGISTER = "Ledger Entry"
WRITE_RIGHTS = {"write", "create", "delete", "submit", "cancel", "amend"}


def has_permission(doc, ptype=None, user=None, **kwargs):
    """BUH-259: entries are read-only for users (also through Report Builder); rows are limited by the allowed organizations."""
    if ptype in WRITE_RIGHTS:
        return False
    from frappe.beeone.registers.rights import has_row_access

    return has_row_access(doc, user, REGISTER)


def permission_query_conditions(user=None):
    """BUH-259: Report Builder, report variants and lists see only the entries of the allowed organizations."""
    from frappe.beeone.registers.rights import query_conditions

    return query_conditions(REGISTER, user)


class LedgerEntry(Document):
    """A posting of the regulated ledger. Written only by the RecordSet of a registrar document."""
