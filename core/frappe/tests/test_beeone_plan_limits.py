# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""The limits of the BeeOne Cloud plan (frappe.beeone.plan_limits): only users and organizations, only in the cloud."""

from unittest.mock import patch

import frappe
from frappe.beeone import plan_limits
from frappe.tests import IntegrationTestCase


def cloud(**conf):
	return patch.dict(frappe.local.conf, {"beeone_cloud": 1, **conf})


def rights(payload):
	return patch.object(plan_limits, "_rights", return_value=payload)


class TestBeeOnePlanLimits(IntegrationTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def make_user(self, enabled=1):
		email = f"plan-limit-{frappe.generate_hash(length=8)}@example.com"
		user = frappe.get_doc({"doctype": "User", "email": email, "first_name": "Ліміт", "last_name": "Тарифу",
			"enabled": enabled, "send_welcome_email": 0, "user_type": "System User",
			"roles": [{"role": "System Manager"}]})
		return user.insert(ignore_permissions=True)

	def test_no_limits_outside_the_cloud(self):
		with patch.dict(frappe.local.conf, {"beeone_cloud": 0, "beeone_max_users": 1}):
			self.assertEqual(plan_limits.limits(), {})
			self.make_user()  # no limit

	def test_site_config_limits(self):
		with cloud(beeone_max_users=3, beeone_max_organizations=1), rights({}):
			self.assertEqual(plan_limits.limits(), {"users": 3, "organizations": 1})

	def test_signed_rights_override_site_config(self):
		with cloud(beeone_max_users=3, beeone_max_organizations=1), rights({"limits": {"users": 25, "organizations": 5}}):
			self.assertEqual(plan_limits.limits(), {"users": 25, "organizations": 5})
		with cloud(beeone_max_users=3), rights({"limits": {"users": 0, "organizations": 0}}):
			self.assertEqual(plan_limits.limits(), {"users": 0, "organizations": 0})

	def test_new_user_over_the_limit_is_refused(self):
		active = plan_limits.active_users()
		with cloud(beeone_max_users=active + 1, beeone_plan="Бізнес"), rights({}):
			self.make_user()
			with self.assertRaises(frappe.ValidationError) as caught:
				self.make_user()
			self.assertIn("Бізнес", str(caught.exception))
			self.make_user(enabled=0)  # a disabled user does not count

	def test_enabling_a_user_over_the_limit_is_refused(self):
		disabled = self.make_user(enabled=0)
		active = plan_limits.active_users()
		with cloud(beeone_max_users=active), rights({}):
			disabled.reload()
			disabled.enabled = 1
			with self.assertRaises(frappe.ValidationError):
				disabled.save(ignore_permissions=True)

	def test_an_active_user_over_the_limit_can_still_be_saved(self):
		user = self.make_user()
		with cloud(beeone_max_users=1), rights({}):
			user.reload()
			user.first_name = "Інше"
			user.save(ignore_permissions=True)  # it was counted already: what exists stays as it is
