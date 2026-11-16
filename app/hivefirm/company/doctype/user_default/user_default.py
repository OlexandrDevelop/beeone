# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""User Default (Налаштування користувачів): one record per user (KOM-016).

Fills, cascades on organization change and reference checks belong to KOM-161…KOM-163.
"""

import frappe
from frappe import _
from frappe.model.document import Document

ADMIN_ROLE = "Адміністратор"


def _sees_all(user) -> bool:
    return user == "Administrator" or ADMIN_ROLE in frappe.get_roles(user)


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Every user works with the own record; foreign records are for the administrator."""
    user = user or frappe.session.user
    if _sees_all(user):
        return True
    return (doc.get("user") or None) == user


def permission_query_conditions(user=None, **kwargs):
    user = user or frappe.session.user
    if _sees_all(user):
        return ""
    return f"`tabUser Default`.`user` = {frappe.db.escape(user)}"


class UserDefault(Document):
    """Main values for new documents, one row per user."""

    def validate(self):
        if not self.user:
            frappe.throw(_("User is not specified"), frappe.ValidationError)
        if self.is_new():
            if frappe.db.exists(self.doctype, self.user):
                frappe.throw(_("Settings already exist for user {0}").format(self.user), frappe.ValidationError)
        elif self.user != self.name:
            frappe.throw(_("User of the settings cannot be changed"), frappe.ValidationError)
