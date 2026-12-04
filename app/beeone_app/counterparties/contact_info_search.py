# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Search and selections over the Contact Info register (KNT-039).

Source of truth: docs/контрагенти/контактна-інформація.md,
"Підсумки та продуктивність" and "Типові запити".
"""

import frappe

MIN_PHONE_DIGITS = 5
PHONE_SUFFIX_LENGTH = 9
ADDRESS_KINDS = ("legal_address", "actual_address")


def _escape_like(text):
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _owner_filter(owner_type):
    return ("AND owner_type = %s", [owner_type]) if owner_type else ("", [])


def find_by_phone(fragment, owner_type=None):
    """Owners whose phone_digits end with the last 9 digits of the fragment."""
    digits = "".join(ch for ch in str(fragment or "") if ch.isdigit())
    if len(digits) < MIN_PHONE_DIGITS:
        return []
    clause, params = _owner_filter(owner_type)
    rows = frappe.db.sql(
        f"""
        SELECT DISTINCT owner_type, owner FROM `tabContact Info`
        WHERE type = 'phone' AND phone_digits LIKE %s {clause}
        ORDER BY owner_type, owner
        """,
        [f"%{digits[-PHONE_SUFFIX_LENGTH:]}", *params],
    )
    return [(row[0], row[1]) for row in rows]


def find_by_email(text, owner_type=None):
    """Owners whose e-mail presentation contains the text, case-insensitive."""
    text = (text or "").strip()
    if not text:
        return []
    clause, params = _owner_filter(owner_type)
    rows = frappe.db.sql(
        f"""
        SELECT DISTINCT owner_type, owner FROM `tabContact Info`
        WHERE type = 'email' AND LOWER(presentation) LIKE %s {clause}
        ORDER BY owner_type, owner
        """,
        [f"%{_escape_like(text.lower())}%", *params],
    )
    return [(row[0], row[1]) for row in rows]


def owners_by_city(owner_type, city, kinds=ADDRESS_KINDS, mode="eq"):
    """Owners by the city of their address rows of the given kinds.

    eq / contains: some such row matches. ne: owner has such rows, and none
    of them has the city. Delivery addresses are not considered by default.
    """
    if mode not in ("eq", "ne", "contains"):
        frappe.throw(f"Unknown mode: {mode}")
    kinds = tuple(kinds)
    if not kinds:
        return []
    needle = (city or "").strip().lower()
    placeholders = ", ".join(["%s"] * len(kinds))
    rows = frappe.db.sql(
        f"""
        SELECT owner, city FROM `tabContact Info`
        WHERE owner_type = %s AND kind IN ({placeholders})
        ORDER BY owner, line_no
        """,
        [owner_type, *kinds],
    )
    matched, all_owners = [], []
    for owner, row_city in rows:
        if owner not in all_owners:
            all_owners.append(owner)
        value = (row_city or "").strip().lower()
        hit = needle in value if mode == "contains" else value == needle
        if hit and owner not in matched:
            matched.append(owner)
    if mode == "ne":
        return [owner for owner in all_owners if owner not in matched]
    return matched


def _values_of(owner_type, owners, type_, column):
    owners = list(owners or [])
    if not owners:
        return []
    placeholders = ", ".join(["%s"] * len(owners))
    rows = frappe.db.sql(
        f"""
        SELECT {column} FROM `tabContact Info`
        WHERE owner_type = %s AND type = %s AND owner IN ({placeholders})
        ORDER BY owner, line_no
        """,
        [owner_type, type_, *owners],
    )
    return [row[0] for row in rows if row[0]]


def emails_of(owner_type, owners):
    """All e-mail presentations of the owners (mailings)."""
    return _values_of(owner_type, owners, "email", "presentation")


def phones_of(owner_type, owners):
    """phone_digits of all phones of the owners (SMS)."""
    return _values_of(owner_type, owners, "phone", "phone_digits")
