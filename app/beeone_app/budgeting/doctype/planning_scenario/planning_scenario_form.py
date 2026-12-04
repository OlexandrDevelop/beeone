# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Planning Scenario form (BUD-003, FND-004).

Source of truth: docs/бюджетування/сценарії-планування.md, "Поведінка полів › Шапка".
Errors and prohibitions are BUD-004 (`validate_scenario`, `scenario_choice`); dates of draft budgets after a periodicity change are BUD-016.
`assign_code` and `enforce_single_default` are called by the controller.
"""

import frappe
from frappe.utils import cint

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Planning Scenario"
DEFAULT_PERIODICITY = "month"


def _get(doc, key, default=None):
	value = doc.get(key, default) if hasattr(doc, "get") else getattr(doc, key, default)
	return default if value is None else value


def assign_code(doc, method=None):
	"""Code Рядок(9): next number of the sequence, given at the first save."""
	if _get(doc, "code"):
		return
	top = frappe.db.sql("""select max(code) from "tabPlanning Scenario" where code ~ '^[0-9]+$'""")[0][0]
	doc.code = f"{int(top or 0) + 1:09d}"


@on_create(DOCTYPE)
def on_create_scenario(doc):
	doc.code = None
	doc.title = None
	doc.periodicity = DEFAULT_PERIODICITY
	doc.is_active = 1
	doc.is_default = 0
	doc.deletion_mark = 0


@on_copy(DOCTYPE)
def on_copy_scenario(doc, source):
	doc.periodicity = _get(source, "periodicity", DEFAULT_PERIODICITY)
	doc.is_active = _get(source, "is_active", 1)
	doc.description = _get(source, "description")
	doc.code = None
	doc.title = f"{_get(source, 'title', '')} (копія)"
	doc.is_default = 0
	doc.deletion_mark = 0


@on_change(DOCTYPE, "is_default")
def on_change_is_default(doc, row=None):
	"""The mark is taken from the previous default on save (enforce_single_default)."""


@on_change(DOCTYPE, "is_active")
def on_change_is_active(doc, row=None):
	"""An inactive scenario is not offered by scenario_query(); existing budgets keep it. No change to the document."""


@on_change(DOCTYPE, "periodicity")
def on_change_periodicity(doc, row=None):
	"""Allowed until the first posted budget (the ban is BUD-004); draft budget dates follow in BUD-016."""


def enforce_single_default(doc, method=None):
	"""on_update: one default scenario; the mark is removed from the others in the database."""
	if not cint(_get(doc, "is_default")):
		return
	others = frappe.get_all(
		DOCTYPE,
		filters={"is_default": 1, "name": ["!=", doc.name]},
		pluck="name",
		ignore_permissions=True,
	)
	for name in others:
		frappe.db.set_value(DOCTYPE, name, "is_default", 0, update_modified=False)


def default_scenario():
	"""Name of the default active scenario (for new budgets and report parameters), or None."""
	return frappe.db.get_value(DOCTYPE, {"is_default": 1, "is_active": 1, "deletion_mark": 0}, "name")


def scenario_query(doctype=None, txt="", searchfield="title", start=0, page_len=20, filters=None):
	"""Choice query: active scenarios not marked for deletion; search by code and title."""
	like = f"%{txt}%"
	return frappe.db.sql(
		"""select name, title, periodicity from "tabPlanning Scenario"
		where is_active = 1 and deletion_mark = 0 and (code like %(like)s or title like %(like)s)
		order by title limit %(page_len)s offset %(start)s""",
		{"like": like, "page_len": page_len, "start": start},
	)


@choice("Budget", "scenario", message="Сценарій „{значення}“ недіючий")
def scenario_choice(doc, row=None):
	"""Budget scenario: active, not marked for deletion (also for reports through scenario_query)."""
	return {"is_active": 1, "deletion_mark": 0}


def has_budgets(name, approved_only=False):
	"""Whether budgets of the scenario exist (only approved ones if approved_only)."""
	if not name or not frappe.db.table_exists("Budget"):
		return False
	filters = {"scenario": name}
	if approved_only:
		filters["state"] = "approved"
	return bool(frappe.db.exists("Budget", filters))


def validate_scenario(doc, method=None):
	"""Server checks on save: title, periodicity, default/active, periodicity lock, deletion mark."""
	title = (_get(doc, "title") or "").strip()
	if not title:
		frappe.throw("Заповніть найменування сценарію")
	doc.title = title
	if not _get(doc, "periodicity"):
		frappe.throw("Заповніть періодичність сценарію")

	if not cint(_get(doc, "deletion_mark")):
		clash = frappe.db.exists(DOCTYPE, {"title": title, "deletion_mark": 0, "name": ["!=", doc.name or ""]})
		if clash:
			frappe.throw(f"Сценарій „{title}“ уже існує")

	is_default = cint(_get(doc, "is_default"))
	if is_default and not cint(_get(doc, "is_active")):
		frappe.throw("Основним може бути лише діючий сценарій")

	before = None if doc.is_new() else frappe.db.get_value(
		DOCTYPE, doc.name, ["periodicity", "is_default", "deletion_mark"], as_dict=True
	)
	if not before:
		return

	if cint(before.is_default) and not is_default:
		frappe.throw("Має бути один основний сценарій")

	if before.periodicity != doc.periodicity and has_budgets(doc.name, approved_only=True):
		frappe.throw("Сценарій використовується в бюджетах; змінити періодичність не можна")

	if cint(_get(doc, "deletion_mark")) and not cint(before.deletion_mark) and has_budgets(doc.name):
		frappe.throw("Сценарій використовується в бюджетах")
