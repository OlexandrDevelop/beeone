# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3103: the reset of the records of the demo visitors keeps what it could not delete and writes the Error Log."""

from unittest.mock import patch

import frappe
from frappe.beeone import demo_mode

from beeone_app.tests.base import BeeOneTestCase


class TestDemoResetJournal(BeeOneTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		demo_mode.ensure_store()
		self.addCleanup(frappe.set_user, "Administrator")
		self.todo = frappe.get_doc({"doctype": "ToDo", "description": "T-3103 " + frappe.generate_hash(length=6)}).insert(ignore_permissions=True).name
		frappe.db.sql(f"DELETE FROM {demo_mode._q(demo_mode.STORE)} WHERE {demo_mode._q('ref_doctype')} = 'ToDo'")
		frappe.db.sql(f"INSERT INTO {demo_mode._q(demo_mode.STORE)} VALUES ('ToDo', %s, '2026-12-25 10:00:00.000000')", (self.todo,))

	def rows(self):
		return [r for r in demo_mode.created_records() if r == ("ToDo", self.todo)]

	def test_undeleted_record_stays_in_the_journal_and_is_logged_with_the_site_and_the_reason(self):
		real = frappe.delete_doc

		def refuse(doctype, name, *args, **kwargs):
			if doctype == "ToDo":
				frappe.throw("still referred to by a test")
			return real(doctype, name, *args, **kwargs)

		with patch.object(frappe, "delete_doc", refuse), patch.object(frappe.db, "commit"):
			result = demo_mode.delete_created()
		self.assertEqual(result["failed"], 1)
		self.assertEqual(len(self.rows()), 1)
		self.assertTrue(frappe.db.exists("ToDo", self.todo))
		log = frappe.get_all("Error Log", filters={"error": ["like", f"%{self.todo}%still referred to by a test%"],
			"method": ["like", f"%{frappe.local.site}%"]}, limit=1)
		self.assertTrue(log)

	def test_record_is_deleted_and_leaves_the_journal_when_it_can_be_deleted(self):
		with patch.object(frappe.db, "commit"):
			result = demo_mode.delete_created()
		self.assertEqual((result["failed"], result["deleted"].get("ToDo")), (0, 1))
		self.assertEqual(self.rows(), [])
		self.assertFalse(frappe.db.exists("ToDo", self.todo))

	def test_delete_of_the_demo_goes_on_after_a_failure_and_raises_with_the_records_and_the_reason(self):
		"""AC3: one record that cannot be deleted does not stop the others; the reset raises with the reason after them."""
		from frappe.beeone import demo

		tag = "t3103-" + frappe.generate_hash(length=6)
		notes = [frappe.get_doc({"doctype": "Note", "title": f"{tag} {i}", "public": 0}).insert(ignore_permissions=True).name for i in range(3)]
		demo.tag_records(tag, "Note", notes)
		provider = {"tag": tag, "documents": [], "catalogs": [("Note", False)]}
		real = frappe.delete_doc
		stuck = notes[1]

		def refuse(doctype, name, *args, **kwargs):
			if name == stuck:
				frappe.throw("blocked by a test")
			return real(doctype, name, *args, **kwargs)

		with patch.object(frappe, "delete_doc", refuse), patch.object(frappe.db, "commit"):
			with self.assertRaisesRegex(frappe.ValidationError, f"Note {stuck}: ValidationError: blocked by a test"):
				demo.delete_demo(provider)
		self.assertEqual(demo.tagged(tag, "Note"), [stuck])


class TestDemoResetFailureLog(BeeOneTestCase):
	"""NPS-1: a failed reset (the nightly job and `bench demo-reset`) keeps an Error Log with the site and the reason after
	the rollback that follows the failure. The commit of the log is real, so the test deletes its record itself."""

	def failing_reset(self):
		from frappe.beeone import demo

		self.reason = "T3103 catalog is still used " + frappe.generate_hash(length=8)
		provider = {"app": "t3103", "tag": "t3103-x", "root_doctype": "Note", "scales": {"small": {}, "medium": {}}, "documents": [], "catalogs": []}

		def refuse(*args, **kwargs):
			frappe.throw(self.reason)

		def clean():
			frappe.db.delete("Error Log", {"error": ["like", f"%{self.reason}%"]})
			frappe.db.commit()

		self.addCleanup(clean)
		return (patch.dict(frappe.local.conf, {"beeone_demo_mode": 1}), patch.object(demo, "get_providers", return_value={"t3103": provider}),
			patch.object(demo, "demo_exists", return_value=True), patch.object(demo, "delete_demo", refuse),
			patch.object(demo_mode, "delete_created", return_value={"deleted": {}, "failed": 0}))

	def log(self):
		return frappe.get_all("Error Log", filters={"method": f"beeone demo reset {frappe.local.site}: failed",
			"error": ["like", f"%{self.reason}%"]}, limit=1)

	def run_with(self, call):
		patches = self.failing_reset()
		for p in patches:
			p.start()
			self.addCleanup(p.stop)
		with self.assertRaises(frappe.ValidationError):
			call()
		# what the job runner and the end of a command do after the failure
		frappe.db.rollback()
		self.assertTrue(self.log())

	def test_nightly_job_keeps_the_error_log_after_the_rollback_of_the_runner(self):
		self.run_with(demo_mode.run_reset_job)

	def test_cli_path_writes_the_error_log_of_the_site_and_the_reason(self):
		def cli():
			try:
				demo_mode.reset()
			except frappe.ValidationError:
				demo_mode.log_reset_failure()  # the branch of `bench beeone demo-reset`
				raise

		self.run_with(cli)
