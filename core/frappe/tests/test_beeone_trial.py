# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""The trial of BeeOne Cloud without a card (frappe.beeone.trial, T-2792): the days left, the read-only mode after the last
day, the payment of the same site through the admin."""

from unittest.mock import MagicMock, patch

import frappe
from frappe.beeone import subscription, trial
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today


def cloud(**conf):
	return patch.dict(frappe.local.conf, {"beeone_cloud": 1, **conf})


def rights(ends_in_days=None, **trial_values):
	"""The signed rights of the site with a trial that ends in so many days (negative: ended); None: no trial."""
	payload = {"cloud": {"plan": "ФОП"}}
	if ends_in_days is not None:
		payload["cloud"]["trial"] = {"ends_on": str(add_days(today(), ends_in_days)), **trial_values}
	return patch.object(subscription, "_rights", return_value=payload)


def request():
	"""A web request: the read-only mode does not spare the Administrator of a request, only the scheduler and the console."""
	return patch.object(frappe.local, "request", MagicMock(), create=True)


def make_todo():
	return frappe.get_doc({"doctype": "ToDo", "description": "Trial " + frappe.generate_hash(length=6)}).insert(ignore_permissions=True)


class TestBeeOneTrial(IntegrationTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_state_counts_the_days_by_the_calendar(self):
		with cloud(), rights(5):
			self.assertEqual(trial.state()["days_left"], 5)
			self.assertFalse(trial.state()["read_only"])
		with cloud(), rights(0):
			self.assertEqual((trial.state()["days_left"], trial.state()["read_only"]), (0, False))  # the last day works
		with cloud(), rights(-1, delete_on=str(add_days(today(), 29))):
			state = trial.state()
			self.assertEqual((state["days_left"], state["read_only"]), (0, True))
			self.assertEqual(state["delete_on"], str(add_days(today(), 29)))

	def test_no_trial_outside_the_cloud_or_without_it_in_the_rights(self):
		with patch.dict(frappe.local.conf, {"beeone_cloud": 0}), rights(-5):
			self.assertIsNone(trial.state())
		with cloud(), rights(None):
			self.assertIsNone(trial.state())
		with cloud(), patch.object(subscription, "_rights", return_value=None):  # no rights or forged ones
			self.assertIsNone(trial.state())

	def test_unsigned_rights_cannot_set_or_lift_the_trial(self):
		import json

		doc = frappe.get_single(subscription.DOCTYPE)
		doc.entitlements = json.dumps({"cloud": {"trial": {"ends_on": str(add_days(today(), -3))}}})
		doc.signature = "bm90IGEgc2lnbmF0dXJl"
		doc.flags.ignore_permissions = True
		doc.save()
		frappe.clear_document_cache(subscription.DOCTYPE, subscription.DOCTYPE)
		with cloud():
			self.assertIsNone(trial.state())  # the signature does not hold: the rights are not trusted

	def test_a_running_trial_and_a_paid_site_are_not_read_only(self):
		with cloud(), rights(3), request():
			make_todo()
		with cloud(), rights(None), request():
			make_todo()

	def test_over_the_trial_nothing_is_created_changed_or_deleted(self):
		todo = make_todo()
		with cloud(), rights(-1), request():
			with self.assertRaises(trial.TrialOverError):
				make_todo()
			todo.reload()
			todo.description = "changed"
			with self.assertRaises(trial.TrialOverError):
				todo.save(ignore_permissions=True)
			with self.assertRaises(trial.TrialOverError):
				frappe.delete_doc("ToDo", todo.name, ignore_permissions=True)
			self.assertTrue(frappe.db.exists("ToDo", todo.name))  # the data stays
			self.assertTrue(frappe.get_doc("ToDo", todo.name))  # and can be read
			self.assertEqual(len(frappe.get_all("ToDo", filters={"name": todo.name})), 1)

	def test_the_subscription_itself_can_be_saved_to_get_the_paid_rights(self):
		with cloud(), rights(-1), request():
			doc = frappe.get_single(subscription.DOCTYPE)
			subscription._store(doc, state=subscription.ACTIVE)  # what `connect` does after the payment

	def test_the_scheduler_and_installs_are_not_stopped(self):
		with cloud(), rights(-1):
			frappe.set_user("Administrator")
			make_todo()  # no web request: the scheduler / the console of the operator
		with cloud(), rights(-1), request(), patch.dict(frappe.flags, {"in_migrate": True}):
			make_todo()

	def test_a_user_in_a_background_job_is_stopped_too(self):
		with cloud(), rights(-1), patch.dict(frappe.session, {"user": "someone@example.com"}):
			with self.assertRaises(trial.TrialOverError):
				make_todo()

	def test_bootinfo_for_the_banner(self):
		info = frappe._dict()
		with cloud(), rights(7):
			trial.extend_bootinfo(info)
		self.assertEqual((info.beeone_trial["days_left"], info.beeone_trial["read_only"]), (7, False))
		self.assertEqual(info.beeone_trial["manager"], 1)  # the test user is the Administrator
		info = frappe._dict()
		with cloud(), rights(None):
			trial.extend_bootinfo(info)
		self.assertNotIn("beeone_trial", info)

	def test_pay_calls_the_admin_for_the_checkout_of_this_site(self):
		with cloud(), patch.object(subscription, "_cloud_call", return_value={"url": "https://pay.example/1"}) as call:
			self.assertEqual(subscription.pay_trial("fop"), "https://pay.example/1")
		method, body = call.call_args.args
		self.assertEqual(method, "pay")
		self.assertEqual(body["plan"], "fop")
		self.assertIn("users", body)
		with cloud(), patch.object(subscription, "_cloud_call", return_value={"url": "u"}) as call:
			subscription.pay_trial()
		self.assertNotIn("plan", call.call_args.args[1])

	def test_only_a_manager_pays(self):
		frappe.set_user("Guest")
		try:
			with self.assertRaises(frappe.PermissionError):
				subscription.pay_trial()
		finally:
			frappe.set_user("Administrator")
