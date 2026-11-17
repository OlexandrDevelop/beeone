# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Access groups of counterparties: allowed groups of the user and the visibility condition (KNT-014).

Source of truth: docs/контрагенти/контрагенти.md, "Поведінка полів › Група доступу";
docs/контрагенти/групи-доступу-контрагентів.md.
"""

import frappe

GROUP_DOCTYPE = "Counterparty Access Group"
CHANGE_GROUP_ROLES = ("Адміністратор", "Керівник")


def allowed_access_groups(user=None):
    """Access groups of counterparties allowed to the user (User Permission); None when not restricted."""
    user = user or frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get(GROUP_DOCTYPE)
    if not entries:
        return None
    return [entry.get("doc") for entry in entries]


def visible_counterparties_condition(user=None):
    """SQL condition of the counterparty visibility; None when the user is not restricted.

    An empty group is visible to everyone ("strict" User Permissions are not enabled).
    """
    allowed = allowed_access_groups(user)
    if allowed is None:
        return None
    condition = "access_group IS NULL OR access_group = ''"
    if allowed:
        values = ", ".join(frappe.db.escape(group) for group in allowed)
        condition += f" OR access_group IN ({values})"
    return f"({condition})"


def can_change_access_group(user=None) -> bool:
    """The right "Зміна групи доступу контрагента": Адміністратор and Керівник."""
    user = user or frappe.session.user
    if user == "Administrator":
        return True
    return bool(set(frappe.get_roles(user)) & set(CHANGE_GROUP_ROLES))
