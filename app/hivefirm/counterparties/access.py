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
    if user == "Administrator" or "System Manager" in frappe.get_roles(user):
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get(GROUP_DOCTYPE)
    if entries is None:
        return None
    return [entry.get("doc") for entry in entries]


def visible_counterparties_condition(user=None, column="access_group"):
    """SQL condition of the counterparty visibility; None when the user is not restricted.

    An empty group is visible to everyone ("strict" User Permissions are not enabled).
    `column` is the (qualified) access group column of the counterparty table.
    """
    allowed = allowed_access_groups(user)
    if allowed is None:
        return None
    condition = f"{column} IS NULL OR {column} = ''"
    if allowed:
        values = ", ".join(frappe.db.escape(group, percent=False) for group in allowed)
        condition += f" OR {column} IN ({values})"
    return f"({condition})"


def restrict_counterparty_rows(user=None, column="counterparty"):
    """Row condition for registers (settlements, sales, purchases) by the dimension "Counterparty".

    Returns `<column> IN (SELECT name FROM tabCounterparty WHERE <visibility>)`; "" when the user is
    not restricted. A register row without a counterparty is not restricted.
    """
    visible = visible_counterparties_condition(user)
    if visible is None:
        return ""
    return (
        f"(coalesce({column}, '') = '' or {column} IN "
        f"(SELECT name FROM `tabCounterparty` WHERE {visible}))"
    )


def is_counterparty_visible(counterparty, user=None) -> bool:
    """True when the counterparty is visible to the user (unknown or empty reference: not restricted)."""
    if not counterparty:
        return True
    condition = visible_counterparties_condition(user)
    if condition is None:
        return True
    if not frappe.db.exists("Counterparty", counterparty):
        return True
    return bool(
        frappe.db.sql(
            f"SELECT name FROM `tabCounterparty` WHERE name = %s AND {condition}", (counterparty,)
        )
    )


def can_change_access_group(user=None) -> bool:
    """The right "Зміна групи доступу контрагента": Адміністратор and Керівник."""
    user = user or frappe.session.user
    if user == "Administrator":
        return True
    return bool(set(frappe.get_roles(user)) & set(CHANGE_GROUP_ROLES))
