# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Source contract: docs/адміністрування/групи-доступу.md.

Access-rights synchronization belongs to separate ADM work. The responsible
user reads only the own group; the rule lives in the has_permission and
permission_query_conditions hooks.
"""

import frappe
from frappe.model.document import Document

ADMIN_ROLE = "Адміністратор"


def _sees_all(user) -> bool:
    return user == "Administrator" or "System Manager" in frappe.get_roles(user) or ADMIN_ROLE in frappe.get_roles(user)


def has_permission(doc, ptype=None, user=None, **kwargs):
    user = user or frappe.session.user
    if _sees_all(user):
        return True
    if ptype not in (None, "read", "select"):
        return False
    return bool(user) and (doc.get("responsible") or None) == user


def permission_query_conditions(user=None, **kwargs):
    user = user or frappe.session.user
    if _sees_all(user):
        return ""
    return f"`tabAccess Group`.`responsible` = {frappe.db.escape(user)}"


class AccessGroup(Document):
    def autoname(self):
        self.name = (self.group_name or "").strip()

    def validate(self):
        self.group_name = (self.group_name or "").strip()
