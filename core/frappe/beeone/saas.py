# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""BeeOne Cloud: a site handed to a customer after the payment (T-2741).

The provisioner of the clients stack (deploy/clients/provisioner.py) renames a ready site of its pool to the customer's
address and calls `setup_tenant` (`bench --site S beeone setup-tenant`): the owner user, the installation key of the
BeeOne admin (the subscription and the AI of the plan) and the limit of users of the plan. The owner gets a link that
sets the password and logs in; the first-run wizard of the site (organization, taxes, bank) follows.
"""

import frappe
from frappe.utils import cint, get_url

OWNER_ROLES = ("System Manager",)
# the roles of the accounting a new owner works with (the ones that exist on the site are given)
WORK_ROLES = ("Адміністратор", "Бухгалтер", "Керівник")


def setup_tenant(email: str, full_name: str = "", installation_key: str = "", max_users: int = 0, url: str = "") -> dict:
	"""Owner user, installation key, users limit; returns {"user", "login_url"}. Idempotent for the same email."""
	email = (email or "").strip().lower()
	if not email or "@" not in email:
		frappe.throw("A valid owner email is required")
	if url:
		frappe.local.conf.host_name = url.rstrip("/")
	first, _, last = (full_name or email.split("@")[0]).strip().partition(" ")
	if not last.strip():
		# the last name of a user is required (KOM-015); a one-word name (often the company) becomes «Власник <name>»
		first, last = "Власник", first or email.split("@")[0]
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
		user.enabled = 1
	else:
		user = frappe.get_doc({
			"doctype": "User", "email": email, "first_name": first or email, "last_name": last or None,
			"user_type": "System User", "send_welcome_email": 0, "language": "uk",
		})
		user.flags.ignore_permissions = True
		user.insert()
	roles = [r for r in OWNER_ROLES + WORK_ROLES if frappe.db.exists("Role", r)]
	user.add_roles(*roles)
	if installation_key:
		account = frappe.get_single("BeeOne Account")
		account.installation_key = installation_key
		account.flags.ignore_permissions = True
		account.save()
	if cint(max_users):
		from frappe.installer import update_site_config

		update_site_config("beeone_max_users", cint(max_users))
	link = user._reset_password(send_email=False)  # «…/update-password?key=…»: the owner sets the password and is in
	frappe.db.commit()
	if installation_key:
		try:
			from frappe.beeone.subscription import check

			check()
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()  # the daily check connects later
	if not str(link).startswith("http"):
		link = get_url(str(link))
	return {"user": email, "login_url": link}
