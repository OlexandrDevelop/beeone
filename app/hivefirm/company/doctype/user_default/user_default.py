# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""User Default (Налаштування користувачів): one record per user (KOM-016).

Fills (KOM-161), cascade and copying (KOM-162) and reference checks (KOM-163).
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


def ask_price_refill(user=None) -> bool:
    """Whether documents ask «Перезаповнити ціни?» for the user; no record means yes."""
    user = user or frappe.session.user
    value = frappe.db.get_value("User Default", user, "ask_price_refill") if frappe.db.exists("User Default", user) else 1
    return bool(value)


@frappe.whitelist()
def copy_user_defaults(source_user, target_user):
    """Create the record of target_user with the values of source_user (administrator or the target user only)."""
    from hivefirm.company.doctype.user_default.user_default_form import COPY_FIELDS

    if not _sees_all(frappe.session.user) and frappe.session.user != target_user:
        frappe.throw(_("Insufficient permissions to copy settings"), frappe.PermissionError)
    if not target_user or not frappe.db.get_value("User", target_user, "enabled"):
        frappe.throw(_("User {0} is not active").format(target_user), frappe.ValidationError)
    if frappe.db.exists("User Default", target_user):
        frappe.throw(_("Settings already exist for user {0}").format(target_user), frappe.ValidationError)
    if not source_user or not frappe.db.exists("User Default", source_user):
        frappe.throw(_("User {0} has no settings").format(source_user), frappe.ValidationError)
    source = frappe.get_doc("User Default", source_user)
    target = frappe.new_doc("User Default")
    target.user = target_user
    for field in COPY_FIELDS:
        target.set(field, source.get(field))
    target.insert(ignore_permissions=True)
    return target.name
