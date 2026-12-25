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
