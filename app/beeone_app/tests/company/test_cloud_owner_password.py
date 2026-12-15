# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The owner of a new BeeOne Cloud site (core `setup_tenant`: System Manager and the work roles given directly, no access
group) sets the password by the reset link as Guest; the roles checks of user_roles must not refuse that save
(2026-12-15: every new cloud signup stopped at «Роль „System Manager“ не належить жодному профілю груп доступу»)."""

import frappe

from beeone_app.company import user_roles
from beeone_app.tests.base import BeeOneTestCase


class TestCloudOwnerPassword(BeeOneTestCase):
	def test_owner_saves_with_unchanged_roles_as_guest(self):
		from frappe.beeone.saas import setup_tenant

		email = f"owner-{frappe.generate_hash(length=8)}@example.com"
		setup_tenant(email, "Тест Власник")
		self.assertIn("System Manager", frappe.get_roles(email))
		frappe.set_user("Guest")
		try:
			user = frappe.get_doc("User", email)
			user.first_name = "Інший"
			user.flags.ignore_permissions = True
			user.save()  # as the reset of the password does
		finally:
			frappe.set_user("Administrator")

	def test_a_new_role_outside_the_groups_is_still_refused(self):
		email = f"user-{frappe.generate_hash(length=8)}@example.com"
		user = frappe.get_doc({"doctype": "User", "email": email, "first_name": "Тест", "last_name": "Користувач",
			"send_welcome_email": 0}).insert(ignore_permissions=True)
		frappe.set_user("Guest")
		try:
			user = frappe.get_doc("User", email)
			user.append("roles", {"role": "Адміністратор"})
			user.flags.ignore_permissions = True
			with self.assertRaises(frappe.PermissionError):
				user.save()
		finally:
			frappe.set_user("Administrator")
