# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""The API of the mobile interface (`/m`, T-2791). Country neutral: the screens are declared by the apps with the hook
`beeone_mobile_screens` (dotted paths to fn() -> [{id, label, icon, tab, data, requires}]); a screen is a function
`data(params) -> {title, blocks}` the shell draws. The devices of a user (Web Push subscription, events, session) are
managed here; a user touches only their own devices.
"""

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import now_datetime

from frappe.beeone.mobile import push

HOOK_SCREENS = "beeone_mobile_screens"
TABS = ("today", "money", "sales", "approvals", "more")


def session_hash() -> str:
	return hashlib.sha256((frappe.session.sid or "").encode()).hexdigest()


def declared_screens() -> list:
	found = []
	for path in frappe.get_hooks(HOOK_SCREENS):
		found.extend(frappe.get_attr(path)() or [])
	return found


def visible_screens() -> list:
	"""The screens the user may open: the one whose DocType the user cannot read is left out."""
	return [s for s in declared_screens() if not s.get("requires") or frappe.has_permission(s["requires"], "read")]


@frappe.whitelist()
def bootstrap() -> dict:
	"""Everything the shell needs on the start."""
	from frappe.beeone import demo_mode

	touch_current_device()
	screens = [{k: s.get(k) for k in ("id", "label", "icon", "tab")} for s in visible_screens()]
	return {
		"user": frappe.session.user,
		"full_name": frappe.utils.get_fullname(),
		"screens": screens,
		"events": push.events(),
		"vapid_key": push.public_key(),
		"demo": bool(demo_mode.enabled()),
		"now": str(now_datetime()),
	}


@frappe.whitelist()
def screen(screen_id: str, params=None) -> dict:
	"""The data of a screen (checked against the declared screens and the rights of the user)."""
	found = next((s for s in visible_screens() if s["id"] == screen_id), None)
	if not found:
		frappe.throw(_("Screen is not available"), frappe.PermissionError)
	params = frappe.parse_json(params) if isinstance(params, str) else (params or {})
	data = frappe.get_attr(found["data"])(params) or {}
	return {"id": screen_id, "title": found["label"], **data, "updated": str(now_datetime())}


# --------------------------------------------------------------------------- devices


def touch_current_device():
	name = frappe.db.get_value("Mobile Device", {"user": frappe.session.user, "session_hash": session_hash()})
	if name:
		frappe.db.set_value("Mobile Device", name, "last_seen", now_datetime(), update_modified=False)


def _user_agent() -> str:
	request = getattr(frappe.local, "request", None)  # no request in a job or a test
	return ((request.headers.get("User-Agent") if request else "") or "")[:300]


def _own_device(name: str):
	doc = frappe.get_doc("Mobile Device", name)
	if doc.user != frappe.session.user:
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return doc


@frappe.whitelist(methods=["POST"])
def register_device(subscription, label=None, events=None) -> dict:
	"""Save the Web Push subscription of this device (the same endpoint is updated, not duplicated)."""
	from frappe.beeone import demo_mode

	if demo_mode.enabled():
		return {"demo": 1, "name": None}  # nothing leaves a demo site, the subscription is not kept
	subscription = frappe.parse_json(subscription) if isinstance(subscription, str) else subscription
	keys = (subscription or {}).get("keys") or {}
	endpoint = (subscription or {}).get("endpoint")
	if not (endpoint and keys.get("p256dh") and keys.get("auth")):
		frappe.throw(_("Wrong push subscription"))
	if not endpoint.startswith("https://"):
		frappe.throw(_("Wrong push subscription"))
	values = {
		"user": frappe.session.user,
		"label": (label or "")[:140],
		"endpoint": endpoint,
		"p256dh": keys["p256dh"],
		"auth": keys["auth"],
		"user_agent": _user_agent(),
		"session_hash": session_hash(),
		"last_seen": now_datetime(),
	}
	if events is not None:
		values["events"] = json.dumps(_known_events(frappe.parse_json(events) if isinstance(events, str) else events))
	name = frappe.db.get_value("Mobile Device", {"user": frappe.session.user, "endpoint": endpoint})
	doc = frappe.get_doc("Mobile Device", name) if name else frappe.new_doc("Mobile Device")
	doc.update(values)
	doc.save(ignore_permissions=True)
	return {"name": doc.name}


def _known_events(chosen) -> list:
	known = {e["id"] for e in push.events()}
	return sorted({e for e in chosen or [] if e in known})


@frappe.whitelist()
def devices() -> list:
	"""The devices of the user; `current` marks the one of this session."""
	mine = session_hash()
	rows = frappe.get_all(
		"Mobile Device",
		filters={"user": frappe.session.user},
		fields=["name", "label", "user_agent", "last_seen", "events", "session_hash", "creation"],
		order_by="creation desc",
	)
	return [
		{
			"name": r.name,
			"label": r.label or r.user_agent or r.name,
			"last_seen": str(r.last_seen or r.creation),
			"events": sorted(push.device_events(r)),
			"current": r.session_hash == mine,
		}
		for r in rows
	]


@frappe.whitelist(methods=["POST"])
def set_events(name: str, events) -> list:
	doc = _own_device(name)
	doc.events = json.dumps(_known_events(frappe.parse_json(events) if isinstance(events, str) else events))
	doc.save(ignore_permissions=True)
	return sorted(push.device_events(doc))


@frappe.whitelist(methods=["POST"])
def revoke_device(name: str) -> dict:
	"""Remove the device and end its session (the user signs in again there)."""
	doc = _own_device(name)
	ended = 0
	sessions = frappe.qb.Table("tabSessions")
	for (sid,) in frappe.qb.from_(sessions).select(sessions.sid).where(sessions.user == doc.user).run():
		if doc.session_hash and hashlib.sha256(sid.encode()).hexdigest() == doc.session_hash:
			frappe.sessions.delete_session(sid, reason="Session Expired")
			ended += 1
	frappe.delete_doc("Mobile Device", name, ignore_permissions=True, force=True)
	return {"revoked": name, "sessions_ended": ended}
