# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Planning Scenario catalog (BUD-002, BUD-003).

Field behaviour is in planning_scenario_form.py; checks are BUD-004,
the predefined "Базовий" element is BUD-005.
"""

from hivefirm.budgeting.doctype.planning_scenario import planning_scenario_form as form
from hivefirm.core.catalog import HiveFirmCatalog


class PlanningScenario(HiveFirmCatalog):
	def autoname(self):
		form.assign_code(self)
		self.name = self.code

	def before_insert(self):
		form.assign_code(self)

	def validate(self):
		super().validate()
		form.validate_scenario(self)

	def on_update(self):
		form.enforce_single_default(self)
