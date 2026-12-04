# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The PIN of the cashier manager (right `cashier_manager_pin`, docs/адміністрування/профілі-доступу.md).

Single source of truth: docs/роздріб/робоче-місце-касира.md («PIN керівника»).
The PIN is 4–6 digits and lives only as a hash in the platform table of passwords (`__Auth`, doctype «User»,
fieldname `cashier_manager_pin`, the same pbkdf2 hash as the login password): no field of a doctype holds it, it is
never shown, returned or logged. The cashier types only the PIN: the manager is the user with the right whose PIN
matches. Wrong PINs are counted per register and shift; after `MAX_ATTEMPTS` the PIN is refused there for
`LOCK_SECONDS`.
"""

from __future__ import annotations

import re

import frappe
from frappe import _
from frappe.query_builder import Table
from frappe.utils import cstr

PIN_FIELD = "cashier_manager_pin"
PIN_ROLES = ("Керівник", "Адміністратор")
ADMIN_ROLES = ("Адміністратор", "System Manager")
PIN_FORMAT = re.compile(r"^[0-9]{4,6}$")
MAX_ATTEMPTS = 5
LOCK_SECONDS = 15 * 60

BAD_FORMAT = "PIN керівника — від 4 до 6 цифр"
PIN_TAKEN = "Цей PIN уже використовується — виберіть інший"
NO_RIGHT = "Користувач {0} не має права «PIN керівника касира»"
NOT_ALLOWED = "Змінити PIN може лише сам керівник або адміністратор"
BAD_PIN = "Невірний PIN керівника"
LOCKED = "Забагато невірних PIN на цій касі: введення PIN заблоковано на {0} хв"

Auth = Table("__Auth")


def has_right(user=None) -> bool:
    """The right «PIN керівника касира»: the profiles «Керівник» and «Адміністратор»."""
    return bool(set(PIN_ROLES) & set(frappe.get_roles(user or frappe.session.user)))


def _is_admin() -> bool:
    return frappe.session.user == "Administrator" or bool(set(ADMIN_ROLES) & set(frappe.get_roles()))


def _target(user):
    """The manager whose PIN changes: oneself, or anyone with the right for an administrator."""
    user = cstr(user).strip() or frappe.session.user
    if user != frappe.session.user and not _is_admin():
        frappe.throw(_(NOT_ALLOWED), frappe.PermissionError)
    if not frappe.db.exists("User", user):
        frappe.throw(_("Користувача {0} не знайдено").format(user), frappe.DoesNotExistError)
    return user


def _hashes(exclude=None) -> list[dict]:
    query = frappe.qb.from_(Auth).select(Auth.name, Auth.password).where(
        (Auth.doctype == "User") & (Auth.fieldname == PIN_FIELD) & (Auth.encrypted == 0)
    )
    if exclude:
        query = query.where(Auth.name != exclude)
    return query.run(as_dict=True)


def _matches(pin, hashed) -> bool:
    from frappe.utils.password import passlibctx

    try:
        return passlibctx.verify(pin, hashed)
    except (ValueError, TypeError):
        return False


@frappe.whitelist()
def pin_state(user=None) -> dict:
    """Whether the user may have a PIN and has one (never the PIN itself)."""
    user = _target(user)
    return {"has_right": has_right(user), "has_pin": bool(frappe.db.exists(
        "__Auth", {"doctype": "User", "name": user, "fieldname": PIN_FIELD}))}


@frappe.whitelist(methods=["POST"])
def set_manager_pin(pin, user=None) -> dict:
    """Set or change the PIN: 4–6 digits, unique among the PINs of the managers; only its hash is stored."""
    from frappe.utils.password import update_password

    user = _target(user)
    if not has_right(user):
        frappe.throw(_(NO_RIGHT).format(user))
    pin = cstr(pin).strip()
    if not PIN_FORMAT.match(pin):
        frappe.throw(_(BAD_FORMAT))
    # two managers with one PIN could not be told apart in the journal
    if any(_matches(pin, row.password) for row in _hashes(exclude=user)):
        frappe.throw(_(PIN_TAKEN))
    update_password(user, pin, doctype="User", fieldname=PIN_FIELD)
    return {"has_pin": True}


@frappe.whitelist(methods=["POST"])
def remove_manager_pin(user=None) -> dict:
    from frappe.utils.password import remove_encrypted_password

    remove_encrypted_password("User", _target(user), PIN_FIELD)
    return {"has_pin": False}


def _attempts_key(pos_register, shift):
    return f"beeone_app:pos_manager_pin:{pos_register}:{shift or '-'}"


def failed_attempts(pos_register, shift=None) -> int:
    return int(frappe.cache.get_value(_attempts_key(pos_register, shift), expires=True, use_local_cache=False) or 0)


def find_manager(pin) -> str | None:
    """The enabled user with the right whose PIN is this one."""
    pin = cstr(pin).strip()
    if not PIN_FORMAT.match(pin):
        return None
    for row in _hashes():
        if _matches(pin, row.password):
            enabled = frappe.db.get_value("User", row.name, "enabled")
            return row.name if enabled and has_right(row.name) else None
    return None


def check(pin, pos_register, shift=None, on_denied=None) -> str:
    """The manager of the PIN, or a refusal. A wrong PIN counts against the register and shift; `on_denied(message,
    attempts)` writes the refusal to the journal (without the PIN) before it is shown."""
    key = _attempts_key(pos_register, shift)
    attempts = failed_attempts(pos_register, shift)
    if attempts >= MAX_ATTEMPTS:
        message = _(LOCKED).format(LOCK_SECONDS // 60)
    else:
        manager = find_manager(pin)
        if manager:
            frappe.cache.delete_value(key)
            return manager
        attempts += 1
        frappe.cache.set_value(key, attempts, expires_in_sec=LOCK_SECONDS)
        message = _(LOCKED).format(LOCK_SECONDS // 60) if attempts >= MAX_ATTEMPTS else _(BAD_PIN)
    if on_denied:
        on_denied(message, attempts)
    frappe.throw(message)
