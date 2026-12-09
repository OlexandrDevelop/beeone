# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""The limits of the BeeOne Cloud plan. The plans differ only by the number of users and organizations: every section
of the program is in every plan.

A site of BeeOne Cloud (site config `beeone_cloud`) takes the limits from the signed rights of its subscription
(`limits` of beeone_admin.api.license.check: the plan may change), or, without them, from the site config written when
the site was handed to the customer (`beeone_max_users`, `beeone_max_organizations`). 0 is no limit. An installation of
its own (not the cloud) has no limits.

Over the limit a new user or organization is refused (also enabling a disabled one); what exists stays as it is.
"""

import frappe
from frappe import _
from frappe.utils import cint

USERS, ORGANIZATIONS = "users", "organizations"
CONFIG_KEYS = {USERS: "beeone_max_users", ORGANIZATIONS: "beeone_max_organizations"}
NOT_COUNTED_USERS = ("Administrator", "Guest")


def _rights() -> dict:
	try:
		from frappe.beeone.subscription import current_rights

		return current_rights() or {}
	except Exception:
		return {}


def limits() -> dict:
	"""{"users": n, "organizations": n} of this site (0: no limit); empty outside BeeOne Cloud."""
	if not cint(frappe.conf.get("beeone_cloud")):
		return {}
	signed = _rights().get("limits") or {}
	return {kind: cint(signed[kind]) if kind in signed else cint(frappe.conf.get(key)) for kind, key in CONFIG_KEYS.items()}


def plan_name() -> str:
	return ", ".join(_rights().get("plans") or []) or frappe.conf.get("beeone_plan") or ""


def check(kind: str, others: int) -> None:
	"""Refuses one more user or organization when `others` (counted without it) already reach the limit."""
	limit = limits().get(kind) or 0
	if not limit or others < limit:
		return
	if kind == USERS:
		message = _("The plan «{0}» allows {1} active users. Disable a user who no longer works or move to a larger plan (BeeOne Subscription).")
	else:
		message = _("The plan «{0}» allows {1} organizations. Mark an organization you do not need for deletion or move to a larger plan (BeeOne Subscription).")
	frappe.throw(message.format(plan_name() or "BeeOne Cloud", limit), title=_("Plan limit"))


def active_organizations() -> int:
	"""The organizations counted by the plan: the apps tell them (hook `beeone_organizations_count`, fn() -> int)."""
	return sum(cint(frappe.get_attr(fn)()) for fn in frappe.get_hooks("beeone_organizations_count"))


def usage() -> dict:
	return {USERS: active_users(), ORGANIZATIONS: active_organizations()}


def active_users(exclude: str | None = None) -> int:
	return frappe.db.count(
		"User",
		{"enabled": 1, "user_type": "System User", "name": ["not in", (*NOT_COUNTED_USERS, exclude or "")]},
	)


def check_user(doc, method=None):
	"""doc_events User.validate: a new active user of the desk, or one enabled again, fits into the plan."""
	if not limits().get(USERS) or doc.name in NOT_COUNTED_USERS:
		return
	if not doc.enabled or doc.user_type != "System User":
		return
	before = None if doc.is_new() else doc.get_doc_before_save()
	if before and before.enabled and before.user_type == "System User":
		return  # it was counted already
	check(USERS, active_users(exclude=doc.name))
