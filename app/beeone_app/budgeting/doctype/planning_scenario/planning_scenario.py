# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Planning Scenario catalog (BUD-002, BUD-003).

Field behaviour is in planning_scenario_form.py; checks are BUD-004,
the predefined "Базовий" element is BUD-005.
"""

import frappe
from frappe.utils import cint

from beeone_app.budgeting.doctype.planning_scenario import planning_scenario_form as form
from beeone_app.core.catalog import HiveFirmCatalog

PREDEFINED_MESSAGE = "Предвизначений елемент видаляти не можна"


class PlanningScenario(HiveFirmCatalog):
	def autoname(self):
		form.assign_code(self)
		self.name = self.code

	def before_insert(self):
		form.assign_code(self)

	def validate(self):
		# before the base check: it would answer with its own text
		self._check_predefined()
		super().validate()
		form.validate_scenario(self)

	def on_update(self):
		form.enforce_single_default(self)

	def on_trash(self):
		if self.get("predefined_id"):
			frappe.throw(PREDEFINED_MESSAGE)

	def _check_predefined(self):
		"""The predefined element cannot be marked for deletion; title and description stay editable (BUD-005)."""
		if not self.get("predefined_id") and not self._old_predefined_id():
			return
		if cint(self.get("deletion_mark")):
			frappe.throw(PREDEFINED_MESSAGE)

	def _old_predefined_id(self):
		if self.is_new():
			return None
		return frappe.db.get_value(self.doctype, self.name, "predefined_id")
