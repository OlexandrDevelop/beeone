# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Source contract: docs/адміністрування/групи-доступу.md.

Access-rights synchronization (roles and User Permissions of the group users,
docs/адміністрування/групи-доступу.md "Синхронізація прав") runs on write, delete
and the deletion mark of a group. The responsible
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


# access kind -> (child table of the group, link field of its rows, DocType of the restriction, "all allowed" flag of the group)
ACCESS_KINDS = {
    "organization": ("organizations", "organization", "Organization", "all_organizations"),
    "warehouse": ("warehouses", "warehouse", "Business Unit", "all_warehouses"),
    "counterparty_group": ("counterparty_groups", "counterparty_access_group", "Counterparty Access Group", "all_counterparty_groups"),
}
SOURCE_FIELD = "access_group_source"


class AccessGroup(Document):
    def autoname(self):
        self.name = (self.group_name or "").strip()

    def validate(self):
        self.group_name = (self.group_name or "").strip()

    def on_update(self):
        users = {row.user for row in self.users or []}
        previous = self.get_doc_before_save()
        if previous:
            users |= {row.user for row in previous.users or []}
        sync_users(users)

    def on_trash(self):
        self.flags.sync_users = {row.user for row in self.users or []}

    def after_delete(self):
        sync_users(self.flags.get("sync_users") or [])


def _active_groups(user):
    """Groups of the user: not marked for deletion, profile not marked either."""
    return frappe.db.sql(
        """select distinct g.name from `tabAccess Group` g
           join `tabAccess Group User` u on u.parent = g.name and u.parenttype = 'Access Group'
           join `tabAccess Profile` p on p.name = g.profile
           where u.user = %s and coalesce(g.deletion_mark, 0) = 0 and coalesce(p.deletion_mark, 0) = 0""",
        (user,),
        pluck=True,
    )


def sync_user_permissions(user):
    """Access kinds of the user from the groups: User Permissions on organizations, units, counterparty access groups."""
    groups = [frappe.get_doc("Access Group", name) for name in _active_groups(user)]
    for kind, (table, link_field, allow, all_flag) in ACCESS_KINDS.items():
        applicable = [
            g
            for g in groups
            if any(r.access_kind == kind for r in frappe.get_cached_doc("Access Profile", g.profile).access_kinds)
        ]
        allowed = set()
        unrestricted = not applicable or any(g.get(all_flag) for g in applicable)
        if not unrestricted:
            allowed = {r.get(link_field) for g in applicable for r in g.get(table) or []}
        existing = frappe.get_all(
            "User Permission",
            filters={"user": user, "allow": allow, SOURCE_FIELD: 1},
            fields=["name", "for_value"],
        )
        keep = set()
        for row in existing:
            if row.for_value in allowed and row.for_value not in keep:
                keep.add(row.for_value)
            else:
                frappe.delete_doc("User Permission", row.name, ignore_permissions=True, force=True)
        for value in sorted(allowed - keep):
            if not value or frappe.db.exists("User Permission", {"user": user, "allow": allow, "for_value": value, "applicable_for": ("is", "not set")}):
                continue
            frappe.get_doc(
                {
                    "doctype": "User Permission",
                    "user": user,
                    "allow": allow,
                    "for_value": value,
                    "apply_to_all_doctypes": 1,
                    SOURCE_FIELD: 1,
                }
            ).insert(ignore_permissions=True)
        if applicable and not unrestricted and not allowed:
            frappe.logger("beeone_app").warning(f"Access groups give {user} no allowed value for {allow}")


def sync_users(users):
    """Roles and restrictions for each user; an error on one user does not stop the others."""
    _forget_empty()
    from beeone_app.administration.doctype.access_profile.access_profile import sync_user_roles

    for user in sorted(set(users)):
        if user in ("Administrator", "Guest") or not frappe.db.exists("User", user):
            continue
        try:
            sync_user_roles(user)
            if "System Manager" not in frappe.get_roles(user):
                sync_user_permissions(user)
        except Exception:
            frappe.log_error(frappe.get_traceback(), f"Access group sync failed for {user}")


def empty_user_permissions(user):
    """Docs групи-доступу.md:43: applicable empty unions deny nonempty values.

    Asked by every permission check (tens of times in a posting), so kept for the request; a change of a group or of
    the users of a group in the request drops it (_forget_empty)."""
    memo = getattr(frappe.local, "hf_empty_user_permissions", None)
    if memo is None:
        memo = frappe.local.hf_empty_user_permissions = {}
    if user not in memo:
        memo[user] = _empty_user_permissions(user)
    return list(memo[user])


def _forget_empty():
    frappe.local.hf_empty_user_permissions = None


def _empty_user_permissions(user):
    if user == "Administrator" or "System Manager" in frappe.get_roles(user):
        return []
    groups = [frappe.get_doc("Access Group", name) for name in _active_groups(user)]
    empty = []
    for kind, (table, link_field, allow, all_flag) in ACCESS_KINDS.items():
        applicable = [g for g in groups if any(
            row.access_kind == kind for row in frappe.get_cached_doc("Access Profile", g.profile).access_kinds
        )]
        if applicable and not any(g.get(all_flag) for g in applicable):
            if not any(row.get(link_field) for g in applicable for row in g.get(table) or []):
                empty.append(allow)
    return empty
