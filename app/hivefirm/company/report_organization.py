# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The organization of the reports (user 2026-11-27): a report opens with the organization the user chose last in any
report; until the first choice, with the main organization of the user (User Default) or of the company. The last
choice is the user's own default ``hivefirm_report_organizations`` (a JSON list), not the main organization of the
documents."""

import json

import frappe

KEY = "hivefirm_report_organizations"


def main_organization():
    from hivefirm.company.settings import get_setting
    from hivefirm.company.user_defaults import get_user_default

    try:
        return get_user_default("organization") or get_setting("default_organization")
    except Exception:
        return None


def last_organizations(user=None):
    raw = frappe.defaults.get_user_default(KEY, user=user)
    try:
        values = json.loads(raw) if raw else []
    except ValueError:
        values = [raw]
    return [v for v in values if isinstance(v, str) and v]


@frappe.whitelist()
def remember(organizations):
    """Keep the organizations of a report the user has just run."""
    values = frappe.parse_json(organizations) if isinstance(organizations, str) and organizations.startswith("[") else organizations
    values = [values] if isinstance(values, str) else list(values or [])
    values = [v for v in values if isinstance(v, str) and v and frappe.db.exists("Organization", v)]
    if not values or frappe.session.user == "Guest":
        return
    if values != last_organizations():
        frappe.defaults.set_user_default(KEY, json.dumps(values, ensure_ascii=False))


def boot_session(bootinfo):
    bootinfo.hivefirm_default_organization = main_organization()
    bootinfo.hivefirm_report_organizations = last_organizations()
