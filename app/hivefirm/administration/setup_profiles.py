"""Supplied Access Profiles (ADM-012).

Source contract: docs/адміністрування/профілі-доступу.md, "Структура:
Предвизначені елементи" and "Відкриті питання".

The profile titled like a platform role gets exactly that role (the docs map
1C profiles to roles by role name); no role is invented here. Role Profile
synchronization and group recalculation stay in ADM-013.

Upgrade rule: a profile is created once. On later runs only roles that were not
offered by an earlier run are added; roles the user removed stay removed and
roles the user added stay. The roles already offered are remembered in a global
default per ``supplied_id``. The administrator profile is the exception: its
composition is owned by the application and kept equal to "all application
roles + System Manager".
"""
import json
from contextlib import contextmanager
from pathlib import Path

import frappe

ADMINISTRATOR = "administrator"
SYSTEM_MANAGER = "System Manager"
# Platform roles that no profile may include (mirrors AccessProfile.validate).
EXCLUDED_ROLES = {"System Manager", "Guest", "All", "Administrator"}
ACCESS_KINDS = ("organization", "warehouse", "counterparty_group")

# (supplied_id, profile_name, description, roles). The administrator roles are
# computed from the application metadata, so its list here is empty.
PROFILES = [
    (ADMINISTRATOR, "Адміністратор", "Усі ролі застосунку та системна роль System Manager", []),
    ("manager", "Керівник", "Перегляд усіх розділів, закриття періоду, спеціальні права керівника", ["Керівник"]),
    ("sales_manager", "Менеджер з продажу", "CRM, продажі, перегляд складу і надходжень грошей", ["Менеджер з продажу"]),
    ("price_manager", "Менеджер з цін", "Зміна цін, читання номенклатури, видів цін і знижок", ["Менеджер з цін"]),
    ("purchaser", "Закупівельник", "Закупівлі, склад", ["Закупівельник"]),
    ("storekeeper", "Комірник", "Склад, відвантаження і надходження за документами", ["Комірник"]),
    ("cashier", "Касир", "Роздріб, каса", ["Касир"]),
    ("accountant", "Бухгалтер-обліковець", "Гроші, взаєморозрахунки, зарплата, майно, фінанси, ПДВ", ["Бухгалтер-обліковець"]),
    # "Основні права" = roles of "Менеджер з продажу" without special roles.
    ("basic_rights", "Основні права", "Ролі профілю «Менеджер з продажу» без спеціальних ролей", ["Менеджер з продажу"]),
]

_ROLES_KEY = "hivefirm_supplied_profile_roles:{}"


def _application_roles() -> list[str]:
    """Roles the application grants on its DocTypes (the same set AccessProfile.validate allows)."""
    roles = set()
    for path in Path(__file__).parents[1].glob("*/doctype/*/*.json"):
        metadata = json.loads(path.read_text(encoding="utf-8"))
        roles.update(p["role"] for p in metadata.get("permissions", []))
    return sorted(roles - EXCLUDED_ROLES)


def _usable(roles: list[str]) -> list[str]:
    """Keep existing, enabled roles in order, without duplicates."""
    result = []
    for role in roles:
        if role not in result and frappe.db.get_value("Role", role, "disabled") == 0:
            result.append(role)
    return result


def _desired_roles(supplied_id: str, roles: list[str]) -> list[str]:
    if supplied_id == ADMINISTRATOR:
        roles = _application_roles() + [SYSTEM_MANAGER]
    return _usable(roles)


@contextmanager
def _system_write():
    """AccessProfile.before_validate keeps supplied fields untouched except in install/patch."""
    previous = frappe.flags.in_patch
    frappe.flags.in_patch = True
    try:
        yield
    finally:
        frappe.flags.in_patch = previous


def _offered(supplied_id: str) -> list[str] | None:
    value = frappe.db.get_global(_ROLES_KEY.format(supplied_id))
    return json.loads(value) if value else None


def _remember(supplied_id: str, roles: list[str]) -> None:
    frappe.db.set_global(_ROLES_KEY.format(supplied_id), json.dumps(roles, ensure_ascii=False))


def _sync_administrator(name: str, desired: list[str]) -> None:
    """Keep the immutable administrator composition equal to the desired one.

    A normal save is refused by the controller for everybody, so the child rows
    are written directly.
    """
    doc = frappe.get_doc("Access Profile", name)
    current = [row.role for row in doc.roles]
    if current != desired:
        frappe.db.delete("Access Profile Role", {"parent": name, "parenttype": "Access Profile"})
        for idx, role in enumerate(desired, start=1):
            frappe.get_doc({
                "doctype": "Access Profile Role", "parent": name, "parenttype": "Access Profile",
                "parentfield": "roles", "idx": idx, "role": role,
            }).db_insert()
    kinds = {row.access_kind: row for row in doc.access_kinds}
    missing = [kind for kind in ACCESS_KINDS if kind not in kinds]
    for kind in ACCESS_KINDS:
        if kind in kinds and not kinds[kind].all_allowed:
            frappe.db.set_value("Access Profile Access Kind", kinds[kind].name, "all_allowed", 1, update_modified=False)
    for offset, kind in enumerate(missing, start=len(kinds) + 1):
        frappe.get_doc({
            "doctype": "Access Profile Access Kind", "parent": name, "parenttype": "Access Profile",
            "parentfield": "access_kinds", "idx": offset, "access_kind": kind, "all_allowed": 1,
        }).db_insert()


def _ensure_profile(supplied_id: str, profile_name: str, description: str, roles: list[str]) -> None:
    desired = _desired_roles(supplied_id, roles)
    if not desired:
        return  # nothing usable to put into the profile: never invent roles
    name = frappe.db.get_value("Access Profile", {"supplied_id": supplied_id})
    adopted = False
    if not name:
        name = frappe.db.get_value("Access Profile", {"profile_name": profile_name})
        adopted = bool(name)

    if not name:
        doc = frappe.get_doc({
            "doctype": "Access Profile", "profile_name": profile_name, "description": description,
            "is_supplied": 1, "supplied_id": supplied_id,
            "roles": [{"role": role} for role in desired],
            "access_kinds": [{"access_kind": kind, "all_allowed": 1} for kind in ACCESS_KINDS] if supplied_id == ADMINISTRATOR else [],
        })
        doc.flags.ignore_permissions = True
        with _system_write():
            doc.insert()
        _remember(supplied_id, desired)
        return

    if adopted:
        # A user profile with the supplied title: mark it, keep its composition.
        frappe.db.set_value("Access Profile", name, {"is_supplied": 1, "supplied_id": supplied_id}, update_modified=False)
        _remember(supplied_id, desired)
        return

    if supplied_id == ADMINISTRATOR:
        _sync_administrator(name, desired)
        _remember(supplied_id, desired)
        return

    offered = _offered(supplied_id)
    if offered is None:
        # Installed before the marker existed: assume the current composition is what was offered.
        _remember(supplied_id, desired)
        return
    new_roles = [role for role in desired if role not in offered]
    if new_roles:
        doc = frappe.get_doc("Access Profile", name)
        present = {row.role for row in doc.roles}
        for role in new_roles:
            if role not in present:
                doc.append("roles", {"role": role})
        doc.flags.ignore_permissions = True
        with _system_write():
            doc.save()
    _remember(supplied_id, sorted(set(offered) | set(desired)))


def ensure_supplied_profiles() -> None:
    """Create or upgrade the supplied profiles; safe to run repeatedly."""
    if not frappe.db.table_exists("Access Profile"):
        return
    for supplied_id, profile_name, description, roles in PROFILES:
        _ensure_profile(supplied_id, profile_name, description, roles)
    frappe.db.commit()


def execute():
    """Patch entry point."""
    ensure_supplied_profiles()
