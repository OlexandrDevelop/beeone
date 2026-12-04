# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""A short shared cache of the heavy part of the catalogs «Номенклатура» and «Контрагенти».

The balances, prices, settlements and turnovers of all the elements are built once and kept in Redis for TTL seconds;
the group, the search, the flags and the sorting are applied per request to that copy. Users with the same roles and
the same user permissions share one copy (the registers are read with get_list, so the row level security is part of
the key). While one request builds a copy the others with the same key wait for it (one build, not fifty).
A posting of any document and a change of an element of the catalogs make a new version (on_change), so the list is
never older than the last posting; TTL is only the upper bound.
"""

import hashlib
import json

import frappe

TTL = 60
LOCK_TIMEOUT = 120
VERSION = "hf_catalog_version"
# the catalogs show these elements and figures; a change of them or a posting renews the copies at once
MASTERS = {"Item", "Counterparty", "Counterparty Contract", "Employee", "Business Unit", "Price Type", "Ledger Account"}


def _version():
    return frappe.cache.get(frappe.cache.make_key(VERSION)) or b"0"


def bump(*_args, **_kwargs):
    """A new version of the data: the copies built before it are not read any more."""
    frappe.cache.incr(frappe.cache.make_key(VERSION))


def on_change(doc, method=None, *args):
    """doc_events «*»: a posting (on_submit / on_cancel / on_repost) or a change of an element the catalogs show.
    after_rename also passes the old name, the new name and the merge flag (`*args`).

    Bumped now and once more after the commit: a copy built meanwhile from the data before the commit is dropped too.
    """
    if method in ("on_update", "on_trash", "after_rename") and doc.doctype not in MASTERS:
        return
    bump()
    frappe.db.after_commit.add(bump)


def _signature(kind, key):
    from frappe.core.doctype.user_permission.user_permission import get_user_permissions

    raw = json.dumps(
        [kind, key, _version(), sorted(frappe.get_roles()), get_user_permissions(frappe.session.user)],
        sort_keys=True,
        default=str,
    )
    return f"hf_catalog:{kind}:{hashlib.sha1(raw.encode()).hexdigest()}"


def cached(kind, key, build, refresh=False, ttl=TTL):
    """The value of `build()` for (kind, key, the access of the user), shared for `ttl` seconds."""
    name = _signature(kind, key)
    if not refresh:
        value = frappe.cache.get_value(name, use_local_cache=False)
        if value is not None:
            return value
    with frappe.cache.lock(frappe.cache.make_key(name + ":lock"), timeout=LOCK_TIMEOUT, blocking_timeout=LOCK_TIMEOUT):
        if not refresh:
            value = frappe.cache.get_value(name, use_local_cache=False)
            if value is not None:
                return value
        value = build()
        frappe.cache.set_value(name, value, expires_in_sec=ttl)
        return value
