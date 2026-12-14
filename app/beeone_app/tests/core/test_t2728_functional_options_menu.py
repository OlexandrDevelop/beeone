# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2728: один продукт — розділи меню вмикають «Функціональні можливості»: вимкнена можливість ховає об'єкти свого
розділу (core/desk.py SECTION_OPTIONS / ITEM_OPTIONS), спільні довідники лишаються."""

import unittest
from unittest import mock

import frappe

from beeone_app.core import desk


def _targets(disabled):
	frappe.local.beeone_target_sections = None
	with mock.patch("beeone_app.company.settings.is_enabled", side_effect=lambda option: option not in disabled and option != "use_fop_mode"):
		return {c["target"] for s in desk.beeone_sections("Administrator") for c in s["commands"]}


class TestFunctionalOptionsMenu(unittest.TestCase):
	def test_disabled_option_hides_its_section(self):
		for option, target in (("use_payroll", "Payroll Accrual"), ("use_fixed_assets", "Fixed Asset"),
				("use_vat_accounting", "Tax Invoice"), ("use_payment_requests", "Payment Request")):
			with self.subTest(option=option):
				self.assertIn(target, _targets(set()))
				self.assertNotIn(target, _targets({option}))

	def test_shared_catalogs_stay(self):
		shown = _targets({"use_payroll", "use_crm"})
		self.assertIn("Employee", shown)
		self.assertIn("counterparty-catalog", shown)

	def test_item_options(self):
		frappe.local.beeone_target_sections = None
		self.assertEqual(desk.item_options({"target": "Payroll Accrual"}), ["use_payroll"])
		self.assertEqual(desk.item_options({"target": "Employee"}), [])
		self.assertEqual(desk.item_options({"target": "pos-workplace"}), ["use_retail"])


if __name__ == "__main__":
	unittest.main()
