# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-3100: the home screen «Мій ФОП» (steps, greeting), the menu of a phone in the mode and the demo of the mode."""

from unittest.mock import patch

import frappe
from frappe.utils import add_days, getdate, nowdate

from beeone_app.company import fop_home, fop_mode
from beeone_app.core import platform
from beeone_app.tests.base import BeeOneTestCase


def due(label, deadline, overdue=False, amount=1000):
	return {"label": label, "period": "IV кв. 2026", "deadline": deadline, "overdue": overdue, "amount": amount}


class TestFopHomeSteps(BeeOneTestCase):
	def steps(self, due_items, *, pending=0, connected=True, declarations=(), missing=()):
		org = frappe.get_all("Organization", pluck="name", limit=1)[0]
		data = {"due": {"items": due_items} if due_items else None, "bank": {"connected": connected}, "pending": {"count": pending}}
		with patch.object(fop_home, "_declarations", return_value=list(declarations)), \
			patch.object(fop_home, "_profile_missing", return_value=list(missing)):
			return fop_home.tasks(org, data)

	def test_open_steps_never_come_with_the_tile_all_is_well(self):
		"""AC1: a debt and an unconnected bank → steps «Закрити борг», «Підключити банк»; there is no «Усе в порядку»."""
		started = str(getdate(frappe.db.get_value("Organization", frappe.get_all("Organization", pluck="name", limit=1)[0], "creation")))
		soon = add_days(nowdate(), 5)
		out = self.steps([due("ЄСВ", add_days(started, 1), overdue=True), due("ЄП", soon)], connected=False)
		keys = [t["key"] for t in out]
		self.assertNotIn("ok", keys)
		self.assertEqual([t["state"] for t in out if t["key"] in ("debt", "bank", "pay")], ["bad", "todo", "todo"])
		self.assertEqual(sum(t["state"] != "done" for t in out), 3)

	def test_all_done_gives_the_tile_all_is_well(self):
		out = self.steps([])
		self.assertTrue(all(t["state"] == "done" for t in out))
		self.assertEqual(out[-1]["key"], "ok")
		self.assertEqual(out[-1]["state"], "done")
		self.assertEqual(sum(t["key"] == "ok" for t in out), 1)

	def test_greeting_name_is_not_the_product_or_the_demo(self):
		"""AC1: «BeeOne» as the name of the owner is not a person's name: the proprietor of the organization is greeted instead."""
		org = frappe.get_all("Organization", pluck="name", limit=1)[0]
		frappe.db.set_value("Organization", org, "proprietor_name", "Петренко Олена Іванівна")
		self.assertEqual(fop_mode.display_name("a@b.ua", "BeeOne", org=org), "Олена Петренко")
		self.assertEqual(fop_mode.display_name("a@b.ua", "Власник BeeOne", org=org), "Олена Петренко")


class TestFopMenuOfPhone(BeeOneTestCase):
	def test_registers_section_is_not_in_the_menu_of_the_mode(self):
		"""AC3: the menu «Ще» has no «Реєстри» (the platform section «registers») in the mode; the declaration is in «Звіти»."""
		from frappe.beeone import shell

		frappe.db.set_single_value("BeeOne Settings", "use_fop_mode", 1)
		frappe.clear_cache()
		self.addCleanup(frappe.db.set_single_value, "BeeOne Settings", "use_fop_mode", 0)
		from beeone_app.company.settings import clear_settings_cache

		clear_settings_cache()
		self.addCleanup(clear_settings_cache)
		frappe.set_user("Administrator")
		ids = [s["id"] for s in shell.get_sections("Administrator")]
		self.assertNotIn("registers", ids)
		self.assertIn("fop-reports", ids)
