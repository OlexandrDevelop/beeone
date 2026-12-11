# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2809: the demo reset passes when a counterparty (also one a demo visitor made) refers to a demo lead source.

The demo deletes its Lead Source before Counterparty (`first_run.DEMO_CATALOGS`), and `LeadSource.on_trash` refuses
a source in use. `first_run.demo_before_delete` clears `Counterparty.lead_source` only for the tagged demo sources;
outside the demo cleanup a used source still cannot be deleted. The commits of the reset are switched off, so the
rollback of the test removes everything it made (as in test_t2780_demo_site).
"""

import secrets
from unittest.mock import patch

import frappe
from frappe.beeone import demo_mode
from frappe.beeone.demo import tag_records, tagged
from frappe.utils import get_first_day, nowdate

from beeone_app.company import first_run
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_edrpou, make_iban
from beeone_app.tests.factories.crm import make_lead_source


def counterparty(title, **values):
	return frappe.get_doc({"doctype": "Counterparty", "counterparty_name": f"{title} {frappe.generate_hash(length=6)}",
		"counterparty_kind": "legal_entity", "is_customer": 1, **values}).insert(ignore_permissions=True)


class TestDemoResetLeadSource(BeeOneTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")

	def test_used_source_is_still_protected_outside_the_demo_cleanup(self):
		source = make_lead_source()
		counterparty("Клієнт", lead_source=source.name)
		with self.assertRaisesRegex(frappe.ValidationError, "використовується"):
			frappe.delete_doc("Lead Source", source.name, ignore_permissions=True)
		self.assertTrue(frappe.db.exists("Lead Source", source.name))

	def test_demo_cleanup_clears_only_links_to_demo_sources(self):
		demo_source, own_source = make_lead_source(), make_lead_source()
		frappe.db.set_value("Lead Source", demo_source.name, "_user_tags", f",{first_run.DEMO_TAG}", update_modified=False)
		to_demo = counterparty("Клієнт демоджерела", lead_source=demo_source.name)
		to_own = counterparty("Клієнт власного джерела", lead_source=own_source.name)
		first_run.demo_before_delete()
		self.assertIsNone(frappe.db.get_value("Counterparty", to_demo.name, "lead_source"))
		self.assertEqual(frappe.db.get_value("Counterparty", to_own.name, "lead_source"), own_source.name)
		frappe.delete_doc("Lead Source", demo_source.name, ignore_permissions=True)
		self.assertFalse(frappe.db.exists("Lead Source", demo_source.name))
		with self.assertRaisesRegex(frappe.ValidationError, "використовується"):
			frappe.delete_doc("Lead Source", own_source.name, ignore_permissions=True)

	def test_reset_passes_when_counterparties_refer_to_a_demo_source(self):
		user = f"demo-{frappe.generate_hash(length=8)}@example.com"
		frappe.get_doc({"doctype": "User", "email": user, "first_name": "Демо", "last_name": "Тест",
			"send_welcome_email": 0}).insert(ignore_permissions=True)
		demo_mode.ensure_store()
		frappe.local.beeone_demo_options = None
		self.addCleanup(setattr, frappe.local, "beeone_demo_options", None)
		tag = frappe.generate_hash(length=6)
		values = {"title": f"ТОВ Демо {tag}", "code": make_edrpou(secrets.randbelow(2_000_000)),
			"warehouse": f"Склад {tag}", "department": f"Офіс {tag}", "iban": make_iban("300001", secrets.randbelow(10**19)),
			"accounting_start_date": str(frappe.db.get_single_value("BeeOne Settings", "accounting_start_date")
				or get_first_day(nowdate()))}
		for p in (patch.dict(frappe.local.conf, {"beeone_demo_mode": 1, "beeone_demo_user": user}),
			patch.object(first_run, "_empty", return_value=True), patch.object(frappe.db, "commit"),
			patch("beeone_app.hooks.run_after_migrate"), patch.object(frappe, "clear_cache"),
			patch.dict(first_run.DEMO, values)):
			p.start()
			self.addCleanup(p.stop)
		# the demo is there (on a site without it the first reset creates it); the small scale has no CRM scenario,
		# so its lead sources are added and tagged as the medium demo tags its own
		demo_mode.reset(scale="small")
		tag_records(first_run.DEMO_TAG, "Lead Source", [make_lead_source().name, make_lead_source().name])
		sources = tagged(first_run.DEMO_TAG, "Lead Source")
		self.assertEqual(len(sources), 2)
		# a visitor converts a lead: the counterparty keeps the demo source (as 00000000058 on demo.beeone.tech)
		frappe.set_user(user)
		visitor = counterparty("Контрагент відвідувача", lead_source=sources[0])
		frappe.set_user("Administrator")
		# a counterparty the visitors purge does not delete (made outside the visitor's records)
		kept = counterparty("Контрагент поза записами відвідувача", lead_source=sources[-1])
		result = demo_mode.reset(scale="small")
		self.assertTrue(result["demo"]["beeone_app"]["check"]["ok"], result["demo"]["beeone_app"]["check"])
		self.assertFalse(frappe.db.exists("Counterparty", {"counterparty_name": visitor.counterparty_name}))
		self.assertTrue(frappe.db.exists("Counterparty", kept.name))
		self.assertIsNone(frappe.db.get_value("Counterparty", kept.name, "lead_source"))
		self.assertFalse(frappe.db.exists("Lead Source", {"name": ["in", sources]}))
