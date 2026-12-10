# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""The trial of BeeOne Cloud without a card (T-2792): the days left and the read-only mode after the trial.

A cloud site that is on a trial gets it in the signed rights of its subscription (`cloud.trial` of
beeone_admin.api.license.check): the last day, and after it the day the site is deleted. The rights are checked with
the public key, so the site cannot change them; they are read even when their `valid_until` has passed (a trial that is
over has no features any more, but the site still has to know it is over).

After the last day the site is read-only: nothing is created, changed, posted or deleted (hooks validate,
before_cancel and on_trash of every doctype), the data stays and the manager sees the banner with the button «Pay» (the
same banner counts the days before the end). The payment happens on the same site: the admin makes the Creem checkout
of this site (`frappe.beeone.subscription.pay_trial`) and, once it is paid, the next check of the rights lifts the mode.
Outside BeeOne Cloud, and for a site that is not on a trial, nothing here acts.
"""

import frappe
from frappe import _
from frappe.utils import cint, date_diff, today

# written while the site is read-only: the subscription itself (to get the paid rights) and the logs of use
ALLOWED = {
	"BeeOne Account", "Activity Log", "Access Log", "Route History", "Error Log", "Console Log", "Notification Log",
	"Email Queue", "Email Queue Recipient", "Prepared Report", "Scheduled Job Log", "Version", "Deleted Document",
	"Document Follow", "Email Flag Queue", "Unhandled Email", "Submission Queue",
}


class TrialOverError(frappe.ValidationError):
	pass


def state() -> dict | None:
	"""{"ends_on", "days_left", "read_only", "delete_on"} of a cloud site on a trial, else None."""
	if not cint(frappe.conf.get("beeone_cloud")):
		return None
	try:
		from frappe.beeone.subscription import DOCTYPE, _rights

		payload = _rights(frappe.get_cached_doc(DOCTYPE))
	except Exception:
		return None
	trial = ((payload or {}).get("cloud") or {}).get("trial")
	if not trial or not trial.get("ends_on"):
		return None
	left = date_diff(trial["ends_on"], today())  # by the calendar of the site: the banner counts down between the checks
	return {"ends_on": trial["ends_on"], "days_left": max(left, 0), "read_only": left < 0, "delete_on": trial.get("delete_on")}


def read_only() -> bool:
	"""The restrictions act: the trial is over, not an install / migrate / the scheduler of the system."""
	if not cint(frappe.conf.get("beeone_cloud")):
		return False
	flags = frappe.flags
	if flags.in_install or flags.in_migrate or flags.in_patch:
		return False
	if frappe.session.user == "Administrator" and not getattr(frappe.local, "request", None):
		return False  # the scheduler and the console of the operator
	trial = state()
	return bool(trial and trial["read_only"])


def check_doc(doc, method=None):
	"""Hook of every doctype (validate, before_cancel, on_trash)."""
	if doc.doctype in ALLOWED or not read_only():
		return
	frappe.throw(
		_("The trial period is over: the site is open for viewing only. Pay for the plan (button «Pay» at the top) — "
		  "your data is kept and you can work further at once."),
		TrialOverError,
		title=_("Trial period is over"),
	)


def extend_bootinfo(bootinfo):
	"""The banner of the manager: days left / read-only. Nothing for a site that is not on a trial."""
	if frappe.session.user == "Guest":
		return
	trial = state()
	if trial:
		bootinfo.beeone_trial = {**trial, "manager": cint("System Manager" in frappe.get_roles())}
