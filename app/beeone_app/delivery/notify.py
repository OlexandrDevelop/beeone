# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Notifications of the delivery section: to the administrators, to the responsible of a waybill."""

import frappe

ADMIN_ROLES = ("Адміністратор", "Менеджер доставки")


def _users_with(roles):
    users = frappe.get_all("Has Role", filters={"role": ["in", list(roles)], "parenttype": "User"}, pluck="parent", distinct=True)
    return [u for u in users if u not in ("Administrator", "Guest") and frappe.db.get_value("User", u, "enabled")]


def notify(users, subject, text=None, document_type=None, document=None):
    """A bell notification (Notification Log); an error of one user never stops the others."""
    for user in dict.fromkeys(users):
        try:
            frappe.get_doc({
                "doctype": "Notification Log", "for_user": user, "type": "Alert", "subject": subject[:140], "email_content": text,
                "document_type": document_type, "document_name": document,
            }).insert(ignore_permissions=True)
        except Exception:
            frappe.log_error(title="Delivery notification")


def notify_admins(subject, text=None):
    notify(_users_with(ADMIN_ROLES), subject, text)
