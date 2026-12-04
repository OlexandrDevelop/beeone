# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""User Default access (KOM-164): auto-creation, cached reading by documents, «is main» lookup.

Source: docs/компанія/налаштування-користувачів.md (Хто пише, Підсумки та продуктивність, Типові запити, Права).
"""

import frappe
from frappe import _

DOCTYPE = "User Default"
CACHE_KEY = "beeone_user_defaults"
MAIN_FIELDS = ("warehouse", "cash_box", "bank_account")
SYSTEM_USERS = ("Administrator", "Guest")


def _is_administrator(user) -> bool:
    from beeone_app.company.doctype.user_default.user_default import _sees_all

    return _sees_all(user)


def ensure_user_default(user):
    """Create the record of the user with the initial values of KOM-161 unless it exists; returns its name."""
    if not user or user in SYSTEM_USERS:
        return None
    if frappe.db.exists(DOCTYPE, user):
        return user
    from beeone_app.company.doctype.user_default.user_default_form import on_create_user_default

    doc = frappe.new_doc(DOCTYPE)
    on_create_user_default(doc)
    doc.user = user
    doc.flags.system_create = True
    doc.insert(ignore_permissions=True)
    return doc.name


def ensure_for_new_user(doc, method=None):
    """User after_insert: the settings record of a new user."""
    ensure_user_default(doc.name)


def get_user_defaults(user=None) -> dict:
    """Values of the user's record (cached per user); no record gives {} with ask_price_refill = True."""
    user = user or frappe.session.user
    if user != frappe.session.user and not _is_administrator(frappe.session.user):
        frappe.throw(_("Insufficient permissions to read settings of another user"), frappe.PermissionError)
    cache = frappe.cache()
    cached = cache.hget(CACHE_KEY, user)
    if cached is not None:
        return dict(cached)
    values = {}
    if frappe.db.exists(DOCTYPE, user):
        values = frappe.get_doc(DOCTYPE, user).as_dict(no_nulls=False, convert_dates_to_str=True)
        values = {
            key: value
            for key, value in values.items()
            if key not in frappe.model.default_fields and key not in frappe.model.child_table_fields
        }
        values["ask_price_refill"] = bool(values.get("ask_price_refill"))
    else:
        values = {"ask_price_refill": True}
    cache.hset(CACHE_KEY, user, values)
    return dict(values)


def get_user_default(field, user=None):
    return get_user_defaults(user).get(field)


def clear_cache(doc=None, method=None):
    """User Default on_update / on_trash: drop the cached values of the user."""
    user = doc.name if doc else None
    if user:
        frappe.cache().hdel(CACHE_KEY, user)
    else:
        frappe.cache().delete_value(CACHE_KEY)


def is_main(field, value) -> list[str]:
    """Users for whom the warehouse, cash box or bank account is the main one (before marking for deletion)."""
    if field not in MAIN_FIELDS:
        frappe.throw(_("Field {0} cannot be a main value").format(field), frappe.ValidationError)
    if not value:
        return []
    return frappe.get_all(DOCTYPE, filters={field: value}, pluck="user", order_by="user")
