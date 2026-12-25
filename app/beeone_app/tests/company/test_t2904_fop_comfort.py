# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2904: the comfort of the FOP mode — page routes, the tiles and the greeting of the desktop, the full-screen pages."""

import json
from pathlib import Path

import frappe

from beeone_app.company import fop_mode
from beeone_app.company.settings import clear_settings_cache
from beeone_app.core import platform
from beeone_app.desk_widgets import fop as fop_widgets
from beeone_app.patches import t2904_fop_page_names
from beeone_app.tests.base import BeeOneTestCase

APP = Path(frappe.get_app_path("beeone_app"))
PAGE_FILES = {"fop-income": "money/page/fop_income/fop_income", "fop-bank": "money/page/fop_bank/fop_bank"}


class TestFopComfort(BeeOneTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(clear_settings_cache)

	def set_options(self, **values):
		for name, value in values.items():
			frappe.db.set_single_value("BeeOne Settings", name, value)
		clear_settings_cache()

	def test_ac1_pages_are_named_as_the_routes(self):
		"""AC1: the name of the Page and the key of its JS are the route of the menu and the widgets."""
		for route, path in PAGE_FILES.items():
			meta = json.loads((APP / f"{path}.json").read_text(encoding="utf-8"))
			self.assertEqual((meta["name"], meta["page_name"]), (route, route))
			self.assertIn(f'frappe.pages["{route}"]', (APP / f"{path}.js").read_text(encoding="utf-8"))
		for route in ("fop-income", "fop-bank"):
			self.assertIn(route, fop_widgets.ROUTES.values())

	def test_ac1_patch_removes_the_old_records_and_repeats_safely(self):
		for name in t2904_fop_page_names.OLD_PAGES:
			if not frappe.db.exists("Page", name):
				frappe.get_doc({"doctype": "Page", "name": name, "page_name": name, "module": "Money", "standard": "No",
					"title": name}).insert(ignore_permissions=True)
		t2904_fop_page_names.execute()
		t2904_fop_page_names.execute()
		for name in t2904_fop_page_names.OLD_PAGES:
			self.assertFalse(frappe.db.exists("Page", name))

	def test_ac2_tiles_of_main_actions_in_the_fop_mode_only(self):
		self.set_options(use_fop_mode=1)
		desks = platform.get_beeone_role_desks()
		tiles = desks["Адміністратор"]["tiles"]
		self.assertEqual(["Рахунок", "Доходи", "Податки", "Звіти", "Банк"], [t["label"] for t in tiles])
		self.assertEqual(["fop-invoice", "fop-income", "fop-taxes", "fop-reports", "fop-bank"], [t["target"] for t in tiles])
		# T-3100: exactly the sections of the mode — no platform section «Реєстри» in the menu «Ще» of a phone
		self.assertEqual(["dashboard", "fop-income", "fop-invoices", "fop-taxes", "fop-reports", "settings"], desks["Керівник"]["sections"])
		self.assertNotIn("registers", desks["Керівник"]["sections"])
		self.set_options(use_fop_mode=0)
		self.assertEqual([{"section": "settings"}], platform.get_beeone_role_desks()["Адміністратор"]["tiles"])

	def test_ac2_greeting_shows_the_name_not_the_login(self):
		self.assertEqual("Олена Петренко", fop_mode.display_name("Administrator", "Administrator", org=self._org("Петренко Олена Іванівна")))
		self.assertEqual("Адміністратор Системи", fop_mode.display_name("a@b.ua", "Адміністратор Системи"))
		self.assertEqual("Олена Петренко", fop_mode.display_name("a@b.ua", "a", org=self._org("Петренко Олена")))
		# the owner of a cloud site is named after the company of the signup: the proprietor is greeted instead
		self.assertEqual("Олена Петренко", fop_mode.display_name("a@b.ua", "ФОП Перевірка Тестова", org=self._org("Петренко Олена")))
		self.assertEqual("Олена Петренко", fop_mode.display_name("a@b.ua", "Перевірка Тестова ФОП", org=self._org("Петренко Олена")))

	def _org(self, proprietor):
		from beeone_app.tests.factories.company import make_organization

		org = make_organization(legal_entity_kind="individual_entrepreneur")
		frappe.db.set_value("Organization", org.name, "proprietor_name", proprietor)
		return org.name

	def test_ac2_boot_gives_the_name_and_the_flag(self):
		org = self._org("Петренко Олена Іванівна")
		self.set_options(default_organization=org, use_fop_mode=1)
		boot = frappe._dict(user_info={frappe.session.user: {"fullname": "Administrator"}})
		fop_mode.boot(boot)
		self.assertEqual(1, boot["beeone_fop_mode"])
		self.assertEqual("Олена Петренко", boot["user_info"][frappe.session.user]["fullname"])
		self.set_options(use_fop_mode=0)
		plain = frappe._dict(user_info={frappe.session.user: {"fullname": "Administrator"}})
		fop_mode.boot(plain)
		self.assertNotIn("beeone_fop_mode", plain)

	def test_ac5_assets_are_included_and_the_pages_are_listed(self):
		from beeone_app import hooks

		self.assertIn("/assets/beeone_app/js/beeone_fop_desk.js", hooks.app_include_js)
		self.assertIn("/assets/beeone_app/css/beeone_fop_desk.css", hooks.app_include_css)
		script = (APP / "public/js/beeone_fop_desk.js").read_text(encoding="utf-8")
		for route in ("fop-invoice", "fop-income", "fop-taxes", "fop-reports", "fop-bank"):
			self.assertIn(f'"{route}"', script)
