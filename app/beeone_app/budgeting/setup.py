# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined Planning Scenario «Базовий» (BUD-005).

Source of truth: docs/бюджетування/сценарії-планування.md, "Структура › Предвизначені елементи".
Created at the first enabling of the constant `use_budgeting`.
"""

import frappe
from frappe.utils import cint

from beeone_app.budgeting.doctype.planning_scenario import planning_scenario_form as form

DOCTYPE = "Planning Scenario"
BASE_ID = "scenario_base"
BASE_TITLE = "Базовий"


def ensure_scenario_catalog():
	"""Register the catalog metadata of Planning Scenario (predefined_field = predefined_id); idempotent."""
	from frappe.beeone import catalog_meta

	matches = frappe.get_all("Catalog", filters={"catalog_doctype": DOCTYPE}, pluck="name")
	if len(matches) > 1:
		raise RuntimeError(f"Multiple Catalog records found for {DOCTYPE}")
	if matches:
		catalog = frappe.get_doc("Catalog", matches[0])
		if catalog.has_groups or catalog.predefined_field not in (None, "", "predefined_id"):
			raise RuntimeError("Planning Scenario Catalog has incompatible configuration")
		if not catalog.predefined_field:
			catalog.predefined_field = "predefined_id"
			catalog.save(ignore_permissions=True)
	else:
		frappe.get_doc(
			{"doctype": "Catalog", "catalog_doctype": DOCTYPE, "has_groups": 0, "predefined_field": "predefined_id"}
		).insert(ignore_permissions=True)
	catalog_meta.clear_cache()


def ensure_base_scenario():
	"""Create the predefined «Базовий» scenario if it does not exist; an existing one is never touched."""
	ensure_scenario_catalog()
	existing = frappe.db.get_value(DOCTYPE, {"predefined_id": BASE_ID}, "name")
	if existing:
		return existing

	# A user scenario with the same title (not marked) becomes the predefined element: titles are unique.
	same_title = frappe.db.get_value(DOCTYPE, {"title": BASE_TITLE, "deletion_mark": 0, "predefined_id": ["is", "not set"]}, "name")
	if same_title:
		frappe.db.set_value(DOCTYPE, same_title, "predefined_id", BASE_ID)
		return same_title

	# The only default is kept: with another active default the predefined one is not default.
	has_default = bool(frappe.db.exists(DOCTYPE, {"is_default": 1}))
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"predefined_id": BASE_ID,
			"title": BASE_TITLE,
			"periodicity": "month",
			"is_default": 0 if has_default else 1,
			"is_active": 1,
			"deletion_mark": 0,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def on_update_settings(doc, method=None):
	"""BeeOne Settings on_update: `use_budgeting` changed from 0 to 1 -> ensure the predefined scenario."""
	if cint(doc.get("use_budgeting")) and doc.has_value_changed("use_budgeting"):
		ensure_base_scenario()
