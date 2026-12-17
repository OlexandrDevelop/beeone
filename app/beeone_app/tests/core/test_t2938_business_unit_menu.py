# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""T-2938: «Склади», «Підрозділи», «Магазини» — три пункти меню на один DocType «Структурна одиниця» з закріпленим
відбором за видом (route_options); «Комірки»; українські мітки полів; «Визначений заздалегідь» замість «Предвизначений»."""

import csv
import json
import unittest
from pathlib import Path
from unittest import mock

import frappe

from beeone_app.core import desk

APP = Path(__file__).resolve().parents[2]
KINDS = {"Склади": "warehouse", "Магазини": "retail_store", "Підрозділи": "department"}


def _commands(user="Administrator"):
	frappe.local.beeone_target_sections = None
	with mock.patch("beeone_app.company.settings.is_enabled", side_effect=lambda option: option != "use_fop_mode"):
		return [(s["id"], c) for s in desk.beeone_sections(user) for c in s["commands"]]


def _fields(*parts):
	data = json.loads(APP.joinpath(*parts).read_text(encoding="utf-8"))
	return {f["fieldname"]: f for f in data["fields"]}


class TestBusinessUnitMenu(unittest.TestCase):
	def test_three_items_of_one_doctype_with_fixed_kind(self):
		found = {c["label"]: (hub, c) for hub, c in _commands() if c["target"] == "Business Unit"}
		self.assertEqual(set(found), set(KINDS), "no «Підрозділи та склади» and no plain list of Business Unit")
		for label, unit_type in KINDS.items():
			with self.subTest(label=label):
				self.assertEqual(found[label][1]["route_options"], {"unit_type": unit_type})
		self.assertEqual(found["Склади"][0], "supply_chain")
		self.assertEqual(found["Магазини"][0], "sales")
		self.assertEqual(found["Підрозділи"][0], "settings")

	def test_stores_follow_retail_option(self):
		frappe.local.beeone_target_sections = None
		with mock.patch("beeone_app.company.settings.is_enabled", side_effect=lambda option: option not in ("use_retail", "use_fop_mode")):
			labels = {c["label"] for s in desk.beeone_sections("Administrator") for c in s["commands"] if c["target"] == "Business Unit"}
		self.assertEqual(labels, {"Склади", "Підрозділи"})

	def test_bins_item_is_named_komirky(self):
		labels = [c["label"] for _hub, c in _commands() if c["target"] == "Storage Bin"]
		self.assertEqual(labels, ["Комірки"])

	def test_other_items_have_no_route_options(self):
		for _hub, c in _commands():
			if c["target"] != "Business Unit":
				self.assertFalse(c.get("route_options"), c["target"])

	def test_shell_passes_route_options(self):
		from frappe.beeone import shell

		frappe.set_user("Administrator")
		frappe.local.beeone_target_sections = None
		with mock.patch("beeone_app.company.settings.is_enabled", side_effect=lambda option: option != "use_fop_mode"):
			sections = shell.get_sections("Administrator")
		units = [c for s in sections for c in s["commands"] if c["target"] == "Business Unit"]
		self.assertEqual(sorted(c["route_options"]["unit_type"] for c in units), sorted(KINDS.values()))
		self.assertEqual(shell._route_options({"a": "b", "c": [1], "d": 2}), {"a": "b", "d": "2"})
		self.assertEqual(shell._route_options("x"), {})


class TestBusinessUnitForm(unittest.TestCase):
	def test_warehouse_only_fields(self):
		fields = _fields("company", "doctype", "business_unit", "business_unit.json")
		for name in ("use_order_scheme", "use_bins", "warehouse_store_section"):
			self.assertIn("unit_type=='warehouse'", fields[name]["depends_on"], name)
		for name in ("retail_price_type", "retail_point_kind"):
			self.assertIn("unit_type=='retail_store'", fields[name]["depends_on"], name)
		self.assertNotIn("department", fields["address"]["depends_on"])

	def test_ukrainian_labels(self):
		rows = {}
		for path in [APP / "translations" / "uk.csv", *APP.glob("*/translations/uk.csv")]:
			with path.open(encoding="utf-8", newline="") as stream:
				for row in csv.reader(stream):
					if len(row) == 2:
						rows[row[0]] = row[1]
		self.assertEqual(rows["Taxable Object Type (20-OPP)"], "Тип об'єкта оподаткування (20-ОПП)")
		self.assertEqual(rows["Ownership"], "Форма власності")
		self.assertEqual(rows["Reported to STS (20-OPP)"], "Повідомлено ДПС (20-ОПП)")
		self.assertEqual(rows["Predefined"], "Визначений заздалегідь")
		self.assertEqual(rows["Bin Warehouse"], "Склад")
		self.assertEqual(rows["Bin Capacity"], "Місткість")
		self.assertEqual(rows["Storage Bin"], "Комірка")

	def test_no_predefined_word_in_translations(self):
		for path in [APP / "translations" / "uk.csv", *APP.glob("*/translations/uk.csv")]:
			with path.open(encoding="utf-8", newline="") as stream:
				for row in csv.reader(stream):
					if len(row) >= 2:
						self.assertNotIn("редвизначен", row[1], f"{path}: {row[0]}")
