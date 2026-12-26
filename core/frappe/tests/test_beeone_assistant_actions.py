# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

"""Client of the AI commands (T-3109): the description of the active window and the executor of the actions.

The executor (public/js/beeone/shell/assistant_actions.js) runs here under node against a fake shell and a fake form
(beeone_assistant_actions_harness.mjs). The test needs no site."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHELL = ROOT / "public" / "js" / "beeone" / "shell"


class TestAssistantActions(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		node = shutil.which("node")
		if not node:
			raise unittest.SkipTest("node is not installed")
		out = subprocess.run(
			[node, str(Path(__file__).with_name("beeone_assistant_actions_harness.mjs")), str(SHELL / "assistant_actions.js")],
			capture_output=True,
			text=True,
			check=True,
		).stdout
		cls.out = json.loads(out)

	def test_context_of_the_window(self):
		o = self.out
		self.assertEqual(o["none"], {"window": {"type": "none"}})
		self.assertEqual(
			o["form"]["window"],
			{
				"type": "form",
				"doctype": "Sales Invoice",
				"name": "SI-0001",
				"is_new": False,
				"docstatus": 1,
				# the head fields only, empty ones and layout fields are not sent; the table is a row count
				"values": {"posting_date": "2026-12-20", "amount": 1200},
				"tables": {"items": 3},
			},
		)
		self.assertTrue(o["fp_changed"])
		self.assertEqual(o["report"]["window"], {"type": "report", "report": "General Ledger"})
		self.assertEqual(o["list"]["window"], {"type": "list", "doctype": "Item"})

	def test_report_opens_with_the_filters_in_a_window(self):
		o = self.out["report_run"]
		self.assertIsNone(o["r"]["error"])
		self.assertEqual(o["log"], ['route:query-report/General Ledger:{"account":"361","company":"Alfa"}'])
		self.assertEqual(o["active"], "query-report/General Ledger")

	def test_new_document_fields_are_set_one_by_one_in_the_order_of_the_metadata(self):
		o = self.out["new_doc"]
		self.assertIsNone(o["r"]["error"])
		# the values came as amount, customer, posting_date; every set_value is finished before the next starts
		self.assertEqual(
			o["log"],
			[
				"set:posting_date=2026-12-20:start",
				"set:posting_date:end",
				"set:customer=Romashka:start",
				"set:customer:end",
				"set:amount=1200:start",
				"set:amount:end",
			],
		)
		# the handler of the change of the customer (a server call) has filled the contract
		self.assertEqual(o["doc"]["contract"], "Contract of Romashka")
		self.assertEqual(o["doc"]["amount"], 1200)

	def test_field_of_the_open_form_changes_through_set_value(self):
		o = self.out["set_values"]
		self.assertEqual(o["log"], ["set:amount=500:start", "set:amount:end"])
		self.assertEqual(o["amount"], 500)

	def test_save_and_submit_wait_for_the_confirmation_and_use_the_form_actions(self):
		o = self.out["unconfirmed"]
		self.assertEqual(o["log"], ["set:customer=Lipa:start", "set:customer:end"])
		self.assertEqual([a["op"] for a in o["r"]["rest"]], ["save", "submit"])
		c = self.out["confirmed"]
		self.assertEqual(c["log"], ["save:Save", "save:Submit"])
		self.assertEqual(c["r"]["done"], ["Saved SI-0002", "Posted SI-0002"])

	def test_cancel_and_deletion_mark_call_the_posting_methods_of_the_form_bar(self):
		o = self.out["cancel"]
		self.assertEqual(
			o["log"],
			[
				'xcall:frappe.beeone.registers.posting.unpost_document:{"doctype":"Sales Invoice","name":"SI-0003"}',
				"reload",
				'xcall:frappe.beeone.registers.posting.toggle_deletion_mark:{"doctype":"Sales Invoice","name":"SI-0003"}',
				"reload",
			],
		)

	def test_error_of_the_core_is_shown_and_not_repeated(self):
		o = self.out["error"]
		self.assertEqual(o["r"]["error"], "Period is closed: 2026-12")
		# one attempt: the second save of the list was not run
		self.assertEqual(o["log"], ["save:Save"])
		# the message of the core still went to its own dialog
		self.assertEqual(o["shown"][0], "<b>Period is closed</b>: 2026-12")

	def test_refusal_of_the_form_does_not_hang_the_chat(self):
		o = self.out
		# a red message of the core (mandatory field): shown in the chat, the form save is not repeated
		self.assertEqual(o["mandatory"]["r"]["error"], "Name is required")
		self.assertEqual(o["mandatory"]["log"], ["save:Save"])
		# the form asks its own question: the action goes on there, the rest of the list is not run
		self.assertEqual(o["dialog"]["log"], ["save:Submit", "confirm:Permanently Submit?"])
		self.assertEqual(o["dialog"]["r"]["done"], ["The form asks for your confirmation: answer it there"])
		self.assertIsNone(o["dialog"]["r"]["error"])
		# the listeners of the core messages are removed after the run
		self.assertTrue(o["msgprint_restored"])

	def test_nothing_is_bypassed(self):
		o = self.out
		self.assertEqual(o["read_only"]["error"], "The field Amount cannot be changed")
		self.assertEqual(o["unknown"]["error"], "The form has no field nope")
		self.assertEqual(o["table"]["error"], "The assistant does not fill the table Items")
		# not a single field was changed by the refused actions (the known field of the mixed list too)
		self.assertEqual(o["sets_after_errors"], [])
		self.assertEqual(o["posted_edit"]["error"], "The document is posted: its fields cannot be changed")
		self.assertIn("drop_database", o["unknown_op"]["error"])

	def test_choice_of_a_candidate_fills_the_field(self):
		self.assertEqual(self.out["pick"]["log"], ["set:customer=Romashka LLC:start", "set:customer:end"])

	def test_static_rules_of_the_files(self):
		for name in ("assistant.js", "assistant_actions.js"):
			text = (SHELL / name).read_text(encoding="utf-8")
			self.assertIsNone(re.search("[Ѐ-ӿ₴]", text), name)
			self.assertNotRegex(text, r"requestAnimationFrame|setInterval", name)
			self.assertNotRegex(text, r"(?i)gemini|openai|anthropic|claude|gpt", name)

	def test_new_labels_are_translated(self):
		po = (ROOT / "locale" / "uk.po").read_text(encoding="utf-8")
		text = (SHELL / "assistant_actions.js").read_text(encoding="utf-8") + (SHELL / "assistant.js").read_text(encoding="utf-8")
		ids = {m.group(2) for m in re.finditer(r'__\(\s*(["\'])((?:\\.|(?!\1).)*)\1', text)}
		missing = sorted(i for i in ids if f'msgid "{i}"' not in po)
		self.assertEqual(missing, [])
