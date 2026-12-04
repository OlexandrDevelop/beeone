# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Factories for administration test data."""

import random
import string

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def _tag(length=6):
    return "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(length))


def make_access_profile(**values):
    """Create an Access Profile, including its supplied role rows."""
    tag = _tag()
    profile_name = values.pop("profile_name", values.pop("title", f"Access Profile {tag}"))
    defaults = {
        "doctype": "Access Profile",
        "name": profile_name,
        "profile_name": profile_name,
        "description": None,
        "is_supplied": 0,
        "supplied_id": None,
        "role_profile": None,
        "deletion_mark": 0,
        "roles": [{"role": "Менеджер з продажу"}],
        "access_kinds": [],
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.administration.doctype.access_profile.access_profile import AccessProfile
    return AccessProfile(defaults)


def make_exchange_rule(**values):
    """Create a saved Exchange Rule with valid defaults matching ADM-006."""
    tag = _tag()
    rule_name = values.get("rule_name") or values.get("title") or f"Exchange Rule {tag}"
    handler = values.get("handler") or values.get("target_doctype") or "bank_statement_import"
    direction = values.get("direction") or values.get("exchange_direction") or "Import"
    if direction in ("import", "sync"):
        direction = "Import"
    elif direction == "export":
        direction = "Export"

    enabled = values.get("enabled", values.get("is_active", 1))
    schedule = values.get("schedule") or "Manual"
    if schedule not in ("Manual", "Hourly", "Daily", "Weekly"):
        schedule = "Manual"

    defaults = {
        "doctype": "Exchange Rule",
        "name": rule_name,
        "rule_name": rule_name,
        "handler": handler,
        "direction": direction,
        "enabled": enabled,
        "schedule": schedule,
        "options": values.get("options", ""),
        "mappings": values.get("mappings", []),
    }
    defaults.update(values)
    defaults["rule_name"] = rule_name
    defaults["handler"] = handler
    defaults["direction"] = direction
    defaults["enabled"] = enabled
    defaults["schedule"] = schedule

    if frappe and hasattr(frappe, "get_doc") and hasattr(frappe, "__file__"):
        meta = frappe.get_meta("Exchange Rule")
        fieldnames = {f.fieldname for f in meta.fields}
        for obsolete in ("title", "exchange_direction", "target_doctype", "format", "is_active", "deletion_mark"):
            if obsolete not in fieldnames and obsolete in defaults:
                defaults.pop(obsolete, None)

        try:
            doc = frappe.get_doc(defaults)
        except ImportError:
            return defaults
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from beeone_app.administration.doctype.exchange_rule.exchange_rule import ExchangeRule
    return ExchangeRule(defaults)


def make_access_group(**values):
    """Create an Access Group (ADM-003) with a supplied profile and no users."""
    tag = _tag()
    group_name = values.pop("group_name", f"Access Group {tag}")
    profile = values.pop("profile", None) or make_access_profile().name
    defaults = {
        "doctype": "Access Group",
        "group_name": group_name,
        "profile": profile,
        "deletion_mark": 0,
        "users": [],
    }
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc


def grant_roles(user, roles):
    """Give the user roles the documented way (KOM-159): an access group whose profile has exactly these roles."""
    roles = list(dict.fromkeys(roles))
    profile = make_access_profile(roles=[{"role": role} for role in roles])
    group = make_access_group(profile=profile.name, users=[{"user": user}])
    frappe.clear_cache(user=user)
    return group
